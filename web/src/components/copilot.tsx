"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, MessageSquare, ShieldCheck } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import Markdown from "react-markdown";
import { useSession } from "@/components/providers";
import { Checkbox, Textarea } from "@/components/ui/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { usePreference } from "@/lib/storage";
import { Button, Notice } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { copilot, runs } from "@/lib/api/endpoints";
import type { CopilotTurn } from "@/lib/api/types";
import { mergeCopilotHistory, subscribeCopilotTurn } from "@/lib/api/copilot-stream";
import { ProjectGuide } from "./voice/project-guide";
import type { GuideSelection } from "@/lib/api/guide";

type CopilotProps = {
  projectId: string; page: string; analysisId?: string; nodeId?: string; suggestions?: string[]; initialQuestion?: string;
  initialMode?: "conversation" | "guide"; selection?: GuideSelection; locationKey?: string;
};

export function Copilot(props: CopilotProps) {
  const { session } = useSession();
  const [mode, setMode] = useState(props.initialMode ?? "conversation");
  return <div>
    <div className="mb-3 flex gap-2" role="group" aria-label="Copilot interaction">
      <Button size="sm" aria-pressed={mode === "conversation"} onClick={() => setMode("conversation")}>Conversation</Button>
      <Button size="sm" aria-pressed={mode === "guide"} onClick={() => setMode("guide")}>Voice guide</Button>
    </div>
    {mode === "guide" ? <ProjectGuide key={`${session?.userId}/${props.projectId}`} projectId={props.projectId} selection={props.selection ?? {page:props.page, analysis_id:props.analysisId, node_id:props.nodeId}} locationKey={props.locationKey ?? props.page} />
      : <ProjectConversation {...props} />}
  </div>;
}

function failureGuidance(code?:string|null) {
  if(code === "NO_BUDGET_CONFIGURED") return "Ask a workspace administrator to configure an AI usage budget, then retry.";
  if(code?.includes("BUDGET")) return "The AI usage budget did not allow this request. Review usage and limits with a workspace administrator.";
  if(code === "PROVIDER_AUTHENTICATION" || code === "PROVIDER_CONFIGURATION") return "The AI provider configuration needs an administrator's attention.";
  if(code === "PROVIDER_RATELIMIT" || code === "PROVIDER_TIMEOUT" || code === "PROVIDER_UNAVAILABLE") return "The AI provider was temporarily unavailable. Try again later.";
  return "This request failed. Inspect the background task for recorded details.";
}

function ProjectConversation({ projectId, page, analysisId, nodeId, suggestions = [], initialQuestion = "" }: CopilotProps) {
  const { session } = useSession();
  const client = useQueryClient();
  const [question, setQuestion] = useState(initialQuestion);
  const [requestId, setRequestId] = useState<string | null>(null);
  const [memory,setMemory]=usePreference(`bs.copilot-memory.${session?.userId}.${projectId}`);
  const [projectMemory,setProjectMemory]=useState(false);
  const [clearing,setClearing]=useState(false);
  const [historyOpen,setHistoryOpen]=useState(page !== "home");
  const questionId=useId();
  const key = ["copilot", session?.userId, projectId];
  const ask = useMutation({
    mutationFn: (id: string) => copilot.ask(projectId, { request_id: id, question: question.trim(), page, analysis_id: analysisId, node_id: nodeId, use_history:memory !== "off", use_project_memory:projectMemory }),
    onSuccess: (turn) => { if (turn.status !== "failed") setQuestion(""); setRequestId(null); },
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  });
  const cancel = useMutation({
    mutationFn:(id: string) => copilot.cancel(projectId,id),
    onSuccess:() => client.invalidateQueries({queryKey:key}),
  });
  const history = useQuery({ queryKey: key, queryFn: async ({ signal }) => mergeCopilotHistory(await copilot.history(projectId, signal),client.getQueryData<CopilotTurn[]>(key)),
    refetchInterval: q => ask.isPending || q.state.data?.some(t => t.status === "pending") ? 3000 : false });
  const streamedTurnId=history.data?.filter(turn => turn.status === "pending").at(-1)?.id;
  return <section className="bs-copilot" aria-label="BuildSphere Copilot">
    <form className="bs-composer" onSubmit={e => {
      e.preventDefault();
      if (!question.trim() || ask.isPending) return;
      const id = requestId ?? crypto.randomUUID();
      setRequestId(id);
      setHistoryOpen(true);
      ask.mutate(id);
    }}>
      <label htmlFor={questionId} className="mb-3 block text-xs font-medium text-muted">Ask about this project</label>
      <Textarea id={questionId} aria-label="Question for project Copilot" className="border-0 bg-transparent text-base" rows={3} value={question} maxLength={2400} disabled={ask.isPending}
        onKeyDown={e => {if(e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.nativeEvent.isComposing) {e.preventDefault();e.currentTarget.form?.requestSubmit();}}}
        placeholder={nodeId ? "What does this component do?" : "Ask a question about this project…"}
        onChange={e => { setRequestId(null); setQuestion(e.target.value); }} />
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-xs text-muted"><MessageSquare className="size-4" aria-hidden />Project Copilot <span className="hidden sm:inline">· {question.length}/2400</span></span>
        <Button type="submit" variant="primary" disabled={!question.trim() || ask.isPending}>{ask.isPending ? "Asking…" : "Ask Copilot"}<ArrowUpRight className="size-4" aria-hidden /></Button>
      </div>
      <p className="mt-3 flex items-center gap-1.5 border-t border-border pt-3 text-xs text-muted"><ShieldCheck className="size-3.5" aria-hidden/>Grounded in project evidence. Actions require your confirmation.</p>
    </form>
    <div className="bs-copilot-preferences flex flex-wrap items-center justify-between gap-2">
      <Checkbox label="Include recent conversation" checked={memory !== "off"} disabled={ask.isPending} onChange={e => {setMemory(e.target.checked ? "recent" : "off");setRequestId(null);}}/>
      <Checkbox label="Include shared project decisions" checked={projectMemory} disabled={ask.isPending} onChange={e => {setProjectMemory(e.target.checked);setRequestId(null);}}/>
      {Boolean(history.data?.length) && <Button size="sm" variant="ghost" disabled={ask.isPending || history.data?.some(t => t.status === "pending")} onClick={() => setClearing(true)}>Clear conversation</Button>}
    </div>
    {suggestions.length > 0 && <div className="bs-copilot-suggestions flex flex-wrap gap-2">{suggestions.map(text =>
      <Button key={text} size="sm" className="h-auto min-h-9 justify-start whitespace-normal py-2 text-left" disabled={ask.isPending} onClick={e => {setQuestion(text); setRequestId(null);e.currentTarget.closest("section")?.querySelector("textarea")?.focus();}}>{text}</Button>)}</div>}
    <details className="bs-conversation" open={historyOpen || Boolean(history.data?.some(t=>t.status === "pending"))} onToggle={e => setHistoryOpen(e.currentTarget.open)}>
      <summary>Conversation history <span className="text-muted">{history.data?.length ?? 0} saved turns</span></summary>
    <QueryState query={history}>{turns => <div className="max-h-[45vh] space-y-4 overflow-auto" aria-live="polite">
      {turns.length === 0 && <p className="py-4 text-sm text-muted">Your project conversations will appear here. Ask a question to begin.</p>}
      {turns.map(turn => <article key={turn.id} className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-semibold">{turn.question}</h2>
        {turn.status === "pending" && (turn.id === streamedTurnId ? <PendingResponse key={turn.id} projectId={projectId} turnId={turn.id} userId={session?.userId}/> : <p className="mt-1 text-xs text-muted">This response is still running. Progress refreshes in the background.</p>)}
        {turn.answer ? <div className="mt-2 space-y-3 break-words text-sm [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-auto [&_pre]:rounded-lg [&_pre]:bg-code [&_pre]:p-3 [&_code]:font-mono [&_h1]:text-lg [&_h2]:font-semibold [&_h3]:font-semibold">
          <Markdown skipHtml components={{img:() => null,h1:({children})=><h3 className="font-semibold">{children}</h3>,h2:({children})=><h3 className="font-semibold">{children}</h3>,h3:({children})=><h3 className="font-semibold">{children}</h3>,h4:({children})=><h3 className="font-semibold">{children}</h3>,h5:({children})=><h3 className="font-semibold">{children}</h3>,h6:({children})=><h3 className="font-semibold">{children}</h3>,a:({href,children}) => <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline">{children}</a>}}>{turn.answer}</Markdown>
        </div> : <p className="mt-1 text-sm">{turn.status === "pending" ? "Queued or generating. You can leave this page and return." : turn.status === "cancelled" ? "Request cancelled." : failureGuidance(turn.failure_code)}</p>}
        {turn.status === "pending" && <Button size="sm" disabled={cancel.isPending} onClick={() => cancel.mutate(turn.id)}>Cancel response</Button>}
        {turn.status === "failed" && <Button size="sm" onClick={() => {setQuestion(turn.question);setRequestId(null);}}>Retry question</Button>}
        <p className="mt-1 text-xs text-muted">AI response · {turn.provider} · {turn.context.project} · {turn.context.path || turn.context.page}</p>
        {Boolean(turn.context.project_decision_ids?.length) && <p className="mt-1 text-xs text-muted">Used {turn.context.project_decision_ids!.length} human-recorded project notes. <Link className="text-accent underline" href={`/projects/${projectId}#engineering-decisions`}>Review decision history</Link></p>}
        {turn.context.run_id && <Link className="mr-3 text-xs text-accent underline" href={`/projects/${projectId}/workflows/${turn.context.run_id}`}>View background task</Link>}
        {turn.context.search_status && <p className="mt-1 text-xs text-muted">{turn.context.search_status}{turn.context.search_matches && ` ${turn.context.search_matches} graph matches.`}</p>}
        {turn.context.analysis_id && turn.context.citations?.map(citation =>
          <Link key={`${citation.path}/${citation.line}`} className="mr-3 text-xs text-accent underline" title={`Supplied evidence window. SHA-256 ${citation.sha256}`} href={`/projects/${projectId}/code?${new URLSearchParams({analysis:turn.context.analysis_id as string,file:citation.path,line:String(citation.line)})}`}>{citation.path}:{citation.line}{citation.end_line ? `–${citation.end_line}` : ""}</Link>)}
        {turn.context.analysis_id && <Link className="text-xs text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis: turn.context.analysis_id, ...(turn.context.node_id ? {node: turn.context.node_id} : {})})}`}>Inspect cited analysis</Link>}
        {turn.status === "complete" && turn.context.analysis_id && <ReviewAction projectId={projectId} projectName={turn.context.project} analysisId={turn.context.analysis_id}/>}
      </article>)}
    </div>}</QueryState>
    </details>

    {ask.error && <Notice tone="warning" title="Copilot could not answer">{ask.error.message}</Notice>}
    {cancel.error && <Notice tone="warning" title="Cancellation failed">{cancel.error.message}</Notice>}
    <ConfirmDialog open={clearing} onClose={() => setClearing(false)} title="Clear your project conversation?" confirmLabel="Clear conversation" tone="danger" onConfirm={async () => {await copilot.clear(projectId);setRequestId(null);await client.invalidateQueries({queryKey:key});}}>
      <p>This removes your completed, failed and cancelled turns in this project. Other people&apos;s conversations are unaffected. Workflow and usage audit records remain. Finish or cancel pending responses first.</p>
    </ConfirmDialog>
  </section>;
}

function PendingResponse({projectId,turnId,userId}:{projectId:string;turnId:string;userId:string|null|undefined}) {
  const client=useQueryClient();
  const [unavailable,setUnavailable]=useState(false);
  useEffect(() => {
    const key=["copilot",userId,projectId];
    return subscribeCopilotTurn(projectId,turnId,snapshot => {
      client.setQueryData<CopilotTurn[]>(key,turns => turns?.map(turn => turn.id === turnId ? {...turn,...snapshot} : turn));
      if(snapshot.status !== "pending") void client.invalidateQueries({queryKey:key});
    },() => {void client.invalidateQueries({queryKey:key});},() => setUnavailable(true));
  },[projectId,turnId,userId,client]);
  return <p className="mt-1 text-xs text-muted">{unavailable ? "Live updates are unavailable. Progress will continue to refresh." : "Generating response. Completed paragraphs appear as they are checked."}</p>;
}

function ReviewAction({projectId,projectName,analysisId}:{projectId:string;projectName:string;analysisId:string}) {
  const [open,setOpen]=useState(false);
  const [runId,setRunId]=useState<string|null>(null);
  const requestId=useRef<string|null>(null);
  return <div className="mt-3 rounded-lg border border-border bg-surface-2 p-3">
    <p className="text-xs font-medium">Continue with the recorded evidence</p>
    <p className="mt-1 text-xs text-muted">Run a read-only inventory, structure and static-risk review of this analysis.</p>
    {runId ? <Link className="mt-2 inline-block text-sm text-accent underline" href={`/projects/${projectId}/workflows/${runId}`}>Open review workflow</Link> : <Button className="mt-2" size="sm" onClick={() => setOpen(true)}>Review this analysis</Button>}
    <ConfirmDialog open={open} onClose={() => setOpen(false)} title="Start an evidence review?" confirmLabel="Start review workflow" onConfirm={async () => {
      requestId.current ??= crypto.randomUUID();
      const run=await runs.startReview(projectId,{analysis_id:analysisId,checks:["inventory","structure","risks"]},requestId.current);
      setRunId(run.id);
    }}>
      <p>The workflow will read the stored file inventory, architecture counts and static-risk references, then save a verified report.</p>
      <p>{projectName} · analysis <span className="font-mono" title={analysisId}>{analysisId.slice(0,8)}</span></p>
      <Link className="text-accent underline" href={`/projects/${projectId}/xray?analysis=${analysisId}`}>Inspect the exact analysis</Link>
      <p>It executes no repository code, makes no AI provider request and approves no engineering changes.</p>
    </ConfirmDialog>
  </div>;
}
