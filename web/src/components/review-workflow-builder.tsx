"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/providers";
import { Checkbox, Field, Select } from "@/components/ui/form";
import { Button, Notice } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { repository, runs } from "@/lib/api/endpoints";
import { usePreference } from "@/lib/storage";

const CHECKS=[
  {key:"inventory",title:"File inventory",detail:"File counts, bytes, languages and excluded content."},
  {key:"structure",title:"Architecture structure",detail:"Recorded node and relationship counts by kind."},
  {key:"risks",title:"Static risk review",detail:"Severity totals and up to 25 finding references."},
] as const;

export function ReviewWorkflowBuilder({projectId}:{projectId:string}) {
  const {session}=useSession();
  const router=useRouter();
  const [saved,setSaved]=usePreference(`bs.review-plan.${session?.userId}.${projectId}`);
  const selected=saved === null ? CHECKS.map(c => c.key as string) : saved.split(",").filter(c => CHECKS.some(check => check.key === c));
  const [choice,setChoice]=useState("");
  const [requestId,setRequestId]=useState<string|null>(null);
  const analyses=useQuery({queryKey:["analyses",projectId],queryFn:({signal}) => repository.analyses(projectId,signal)});
  const ready=itemsOf(analyses.data).filter(a => a.status === "ready");
  const analysis=ready.find(a => a.id === choice) ?? ready[0];
  const start=useMutation({mutationFn:async () => {
    if(!analysis || !selected.length) throw new Error("Select an analysis and at least one check.");
    const id=requestId ?? crypto.randomUUID();setRequestId(id);
    return runs.startReview(projectId,{analysis_id:analysis.id,checks:selected},id);
  },onSuccess:run => router.push(`/projects/${projectId}/workflows/${run.id}`)});
  const changed=() => {setRequestId(null);start.reset();};
  return <div className="space-y-4">
    <p className="text-sm text-muted">Compose a read-only review from supported checks. Your selection is saved in this browser. Starting the workflow persists its exact analysis and checks, runs them on the worker and stores a verified report.</p>
    <QueryState query={analyses}>{() => analysis ? <Field label="Analysis to review">{props => <Select {...props} disabled={start.isPending} value={analysis.id} onChange={e => {setChoice(e.target.value);changed();}}>{ready.map(a => <option key={a.id} value={a.id}>{a.created_at} · {a.id.slice(0,8)}</option>)}</Select>}</Field> : <EmptyState title="Complete a repository import first" description="The workflow needs a completed immutable analysis." />}</QueryState>
    <fieldset disabled={start.isPending} className="grid gap-3 sm:grid-cols-3">
      <legend className="mb-2 text-sm font-medium">Choose review checks</legend>
      {CHECKS.map(check => <div key={check.key} className={`rounded-lg border p-4 ${selected.includes(check.key) ? "border-accent bg-accent-bg" : "border-border"}`}>
        <Checkbox label={check.title} checked={selected.includes(check.key)} onChange={e => {setSaved((e.target.checked ? [...selected,check.key] : selected.filter(key => key !== check.key)).join(","));changed();}}/>
        <p className="mt-3 text-xs text-muted">{check.detail}</p>
      </div>)}
    </fieldset>
    <div className="rounded-lg border border-border bg-surface-2 p-4" aria-label="Review workflow preview">
      <p className="text-xs text-muted">Configuration preview · no work has started</p>
      <ol className="mt-3 flex flex-wrap items-center gap-2 text-sm"><li className="rounded border border-border bg-surface px-3 py-2">Selected analysis</li><li aria-hidden="true">→</li><li className="rounded border border-border bg-surface px-3 py-2">{selected.length ? `${selected.length} independent checks` : "Choose a check"}</li><li aria-hidden="true">→</li><li className="rounded border border-border bg-surface px-3 py-2">Verified report</li></ol>
      <p className="mt-3 text-xs text-muted">Unselected checks are skipped. The report waits for the selected checks to finish. Run details expose recorded dependencies, cancellation, attempts and results.</p>
    </div>
    {start.error && <Notice tone="warning" title="Review workflow could not start">{start.error.message}</Notice>}
    <Button variant="primary" disabled={!analysis || !selected.length || start.isPending} onClick={() => start.mutate()}>{start.isPending ? "Starting review…" : "Start review workflow"}</Button>
    <p className="text-xs text-muted">This workflow reads stored evidence and writes a report. It runs no repository code and calls no AI provider.</p>
  </div>;
}
