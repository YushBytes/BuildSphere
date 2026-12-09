"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, MessageSquare } from "lucide-react";
import { useState } from "react";
import Link from "next/link";
import Markdown from "react-markdown";
import { useSession } from "@/components/providers";
import { Checkbox, Textarea } from "@/components/ui/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { usePreference } from "@/lib/storage";
import { Button, Notice } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { copilot } from "@/lib/api/endpoints";

function failureGuidance(code?:string|null) {
  if(code === "NO_BUDGET_CONFIGURED") return "Ask a workspace administrator to configure an AI usage budget, then retry.";
  if(code?.includes("BUDGET")) return "The AI usage budget did not allow this request. Review usage and limits with a workspace administrator.";
  if(code === "PROVIDER_AUTHENTICATION" || code === "PROVIDER_CONFIGURATION") return "The AI provider configuration needs an administrator's attention.";
  if(code === "PROVIDER_RATELIMIT" || code === "PROVIDER_TIMEOUT" || code === "PROVIDER_UNAVAILABLE") return "The AI provider was temporarily unavailable. Try again later.";
  return "This request failed. Inspect the background task for recorded details.";
}

export function Copilot({ projectId, page, analysisId, nodeId, suggestions = [] }: {
  projectId: string; page: string; analysisId?: string; nodeId?: string; suggestions?: string[];
}) {
  const { session } = useSession();
  const client = useQueryClient();
  const [question, setQuestion] = useState("");
  const [requestId, setRequestId] = useState<string | null>(null);
  const [memory,setMemory]=usePreference(`bs.copilot-memory.${session?.userId}.${projectId}`);
  const [clearing,setClearing]=useState(false);
  const key = ["copilot", session?.userId, projectId];
  const ask = useMutation({
    mutationFn: (id: string) => copilot.ask(projectId, { request_id: id, question: question.trim(), page, analysis_id: analysisId, node_id: nodeId, use_history:memory !== "off" }),
    onSuccess: (turn) => { if (turn.status !== "failed") setQuestion(""); setRequestId(null); },
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  });
  const cancel = useMutation({
    mutationFn:(id: string) => copilot.cancel(projectId,id),
    onSuccess:() => client.invalidateQueries({queryKey:key}),
  });
  const history = useQuery({ queryKey: key, queryFn: ({ signal }) => copilot.history(projectId, signal),
    refetchInterval: q => ask.isPending || q.state.data?.some(t => t.status === "pending") ? 3000 : false });
  return <section className="space-y-3" aria-label="BuildSphere Copilot">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Checkbox label="Include recent conversation" checked={memory !== "off"} disabled={ask.isPending} onChange={e => {setMemory(e.target.checked ? "recent" : "off");setRequestId(null);}}/>
      {Boolean(history.data?.length) && <Button size="sm" variant="ghost" disabled={ask.isPending || history.data?.some(t => t.status === "pending")} onClick={() => setClearing(true)}>Clear conversation</Button>}
    </div>
    {suggestions.length > 0 && <div className="flex flex-wrap gap-2">{suggestions.map(text =>
      <Button key={text} size="sm" className="h-auto min-h-9 justify-start whitespace-normal py-2 text-left" disabled={ask.isPending} onClick={() => {setQuestion(text); setRequestId(null);}}>{text}</Button>)}</div>}
    <QueryState query={history}>{turns => <div className="max-h-[45vh] space-y-4 overflow-auto" aria-live="polite">
      {turns.map(turn => <article key={turn.id} className="border-l-2 border-border pl-3">
        <p className="text-sm font-semibold">{turn.question}</p>
        {turn.answer ? <div className="mt-2 space-y-3 break-words text-sm [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-auto [&_pre]:rounded-lg [&_pre]:bg-code [&_pre]:p-3 [&_code]:font-mono [&_h1]:text-lg [&_h2]:font-semibold [&_h3]:font-semibold">
          <Markdown skipHtml components={{img:() => null,a:({href,children}) => <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline">{children}</a>}}>{turn.answer}</Markdown>
        </div> : <p className="mt-1 text-sm">{turn.status === "pending" ? "Queued or generating. You can leave this page and return." : turn.status === "cancelled" ? "Request cancelled." : failureGuidance(turn.failure_code)}</p>}
        {turn.status === "pending" && <Button size="sm" disabled={cancel.isPending} onClick={() => cancel.mutate(turn.id)}>Cancel response</Button>}
        {turn.status === "failed" && <Button size="sm" onClick={() => {setQuestion(turn.question);setRequestId(null);}}>Retry question</Button>}
        <p className="mt-1 text-xs text-muted">AI response · {turn.provider} · {turn.context.project} · {turn.context.path || turn.context.page}</p>
        {turn.context.run_id && <Link className="mr-3 text-xs text-accent underline" href={`/projects/${projectId}/workflows/${turn.context.run_id}`}>View background task</Link>}
        {turn.context.search_status && <p className="mt-1 text-xs text-muted">{turn.context.search_status}{turn.context.search_matches && ` ${turn.context.search_matches} graph matches.`}</p>}
        {turn.context.analysis_id && turn.context.citations?.map(citation =>
          <Link key={`${citation.path}/${citation.line}`} className="mr-3 text-xs text-accent underline" title={`SHA-256 ${citation.sha256}`} href={`/projects/${projectId}/code?${new URLSearchParams({analysis:turn.context.analysis_id as string,file:citation.path,line:String(citation.line)})}`}>{citation.path}:{citation.line}</Link>)}
        {turn.context.analysis_id && <Link className="text-xs text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis: turn.context.analysis_id, ...(turn.context.node_id ? {node: turn.context.node_id} : {})})}`}>Inspect cited analysis</Link>}
      </article>)}
    </div>}</QueryState>
    <form className="rounded-xl border border-border-strong bg-surface p-3 shadow-sm" onSubmit={e => {
      e.preventDefault();
      if (!question.trim() || ask.isPending) return;
      const id = requestId ?? crypto.randomUUID();
      setRequestId(id);
      ask.mutate(id);
    }}>
      <Textarea aria-label="Question for project Copilot" className="border-0 bg-transparent text-base" rows={3} value={question} maxLength={2400} disabled={ask.isPending}
        placeholder={nodeId ? "What does this component do?" : "Ask a question about this project…"}
        onChange={e => { setRequestId(null); setQuestion(e.target.value); }} />
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-xs text-muted"><MessageSquare className="size-4" aria-hidden />Project Copilot</span>
        <Button type="submit" variant="primary" disabled={!question.trim() || ask.isPending}>{ask.isPending ? "Asking…" : "Ask Copilot"}<ArrowUpRight className="size-4" aria-hidden /></Button>
      </div>
    </form>
    {ask.error && <Notice tone="warning" title="Copilot could not answer">{ask.error.message}</Notice>}
    {cancel.error && <Notice tone="warning" title="Cancellation failed">{cancel.error.message}</Notice>}
    <ConfirmDialog open={clearing} onClose={() => setClearing(false)} title="Clear your project conversation?" confirmLabel="Clear conversation" tone="danger" onConfirm={async () => {await copilot.clear(projectId);setRequestId(null);await client.invalidateQueries({queryKey:key});}}>
      <p>This removes your completed, failed and cancelled turns in this project. Other people&apos;s conversations are unaffected. Workflow and usage audit records remain. Finish or cancel pending responses first.</p>
    </ConfirmDialog>
  </section>;
}
