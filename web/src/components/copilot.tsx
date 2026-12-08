"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, MessageSquare } from "lucide-react";
import { useState } from "react";
import Link from "next/link";
import { useSession } from "@/components/providers";
import { Textarea } from "@/components/ui/form";
import { Button, Notice } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { copilot } from "@/lib/api/endpoints";

export function Copilot({ projectId, page, analysisId, nodeId }: {
  projectId: string; page: string; analysisId?: string; nodeId?: string;
}) {
  const { session } = useSession();
  const client = useQueryClient();
  const [question, setQuestion] = useState("");
  const [requestId, setRequestId] = useState<string | null>(null);
  const key = ["copilot", session?.userId, projectId];
  const history = useQuery({ queryKey: key, queryFn: ({ signal }) => copilot.history(projectId, signal),
    refetchInterval: q => q.state.data?.some(t => t.status === "pending" && Date.now()-Date.parse(t.created_at) < 120_000) ? 3000 : false });
  const ask = useMutation({
    mutationFn: (id: string) => copilot.ask(projectId, { request_id: id, question: question.trim(), page, analysis_id: analysisId, node_id: nodeId }),
    onSuccess: (turn) => { if (turn.status !== "failed") setQuestion(""); setRequestId(null); },
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  });
  return <section className="space-y-3" aria-label="BuildSphere Copilot">
    <QueryState query={history}>{turns => <div className="max-h-[45vh] space-y-4 overflow-auto" aria-live="polite">
      {turns.map(turn => <article key={turn.id} className="border-l-2 border-border pl-3">
        <p className="text-sm font-semibold">{turn.question}</p>
        <p className="mt-1 whitespace-pre-wrap text-sm">{turn.answer ?? (turn.status === "pending" ? "Awaiting a provider response." : "This request failed.")}</p>
        <p className="mt-1 text-xs text-muted">{turn.provider} · {turn.context.project} · {turn.context.path || turn.context.page}</p>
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
  </section>;
}
