"use client";

import {useEffect,useState} from "react";
import {useMutation,useQuery,useQueryClient} from "@tanstack/react-query";
import Link from "next/link";
import {decisions} from "@/lib/api/endpoints";
import type {ProjectDecision} from "@/lib/api/types";
import {formatDateTime} from "@/lib/format";
import {Field,Input,Textarea} from "@/components/ui/form";
import {Button,Panel,Badge} from "@/components/ui/primitives";
import {Pager} from "@/components/ui/data";
import {QueryState} from "@/components/ui/states";

export function DecisionJournal({projectId}:{projectId:string}) {
  const client=useQueryClient();
  const [offset,setOffset]=useState(0),[editing,setEditing]=useState(false);
  const [title,setTitle]=useState(""),[decision,setDecision]=useState(""),[rationale,setRationale]=useState("");
  const [previous,setPrevious]=useState<ProjectDecision|null>(null),[requestId,setRequestId]=useState<string|null>(null);
  const history=useQuery({queryKey:["project-decisions",projectId,offset],queryFn:({signal}) => decisions.list(projectId,offset,signal)});
  const dirty=editing && (title !== (previous?.title ?? "") || decision !== (previous?.decision ?? "") || rationale !== (previous?.rationale ?? ""));
  useEffect(() => {
    if(!dirty) return;
    const warn=(event:BeforeUnloadEvent) => {event.preventDefault();event.returnValue="";};
    window.addEventListener("beforeunload",warn);
    return () => window.removeEventListener("beforeunload",warn);
  },[dirty]);
  const save=useMutation({mutationFn:(id:string) => decisions.record(projectId,{
    request_id:id,title:title.trim(),decision:decision.trim(),rationale:rationale.trim(),
    ...(previous ? {supersedes_id:previous.id,...(previous.analysis_id ? {analysis_id:previous.analysis_id} : {})} : {}),
  }),onSuccess:async () => {setEditing(false);setRequestId(null);setOffset(0);await Promise.all([client.invalidateQueries({queryKey:["project-decisions",projectId]}),client.invalidateQueries({queryKey:["project-audit",projectId]})]);}});
  function edit(row:ProjectDecision|null) {
    setPrevious(row);setTitle(row?.title ?? "");setDecision(row?.decision ?? "");setRationale(row?.rationale ?? "");
    setRequestId(null);save.reset();setEditing(true);
  }
  return <section id="engineering-decisions" aria-label="Engineering decision journal" className="scroll-mt-20">
    <Panel title="Engineering decisions" description="Shared project notes with preserved revision history. Copilot can include the three latest current notes when you choose Include shared project decisions.">
      <p className="mb-3 text-xs text-muted">Visible to project members. Recording a note does not approve a specification, code change or deployment.</p>
      {!editing && <Button onClick={() => edit(null)}>Record a decision</Button>}
      {editing && <form className="my-3 space-y-3 rounded-lg border border-border p-3" onSubmit={event => {
        event.preventDefault();if(save.isPending) return;const id=requestId ?? crypto.randomUUID();setRequestId(id);save.mutate(id);
      }}>
        {previous && <p className="text-xs text-muted">Revising “{previous.title}”. Its original entry will remain in history.</p>}
        <Field label="Decision title" required>{field => <Input {...field} name="decision_title" autoComplete="off" required maxLength={120} value={title} disabled={save.isPending} onChange={e => {setTitle(e.target.value);setRequestId(null);}}/>}</Field>
        <Field label="Decision" required>{field => <Textarea {...field} name="decision" autoComplete="off" required maxLength={1600} rows={3} value={decision} disabled={save.isPending} onChange={e => {setDecision(e.target.value);setRequestId(null);}}/>}</Field>
        <Field label="Rationale" required>{field => <Textarea {...field} name="rationale" autoComplete="off" required maxLength={1600} rows={3} value={rationale} disabled={save.isPending} onChange={e => {setRationale(e.target.value);setRequestId(null);}}/>}</Field>
        {save.error && <p role="alert" className="text-xs text-danger">{save.error.message}</p>}
        <div className="flex gap-2"><Button type="submit" variant="primary" disabled={save.isPending}>{save.isPending ? "Recording…" : "Save decision"}</Button><Button disabled={save.isPending} onClick={() => setEditing(false)}>Cancel</Button></div>
      </form>}
      <QueryState query={history}>{data => <div className="mt-4 space-y-3">
        {!data.items.length && <p className="text-sm text-muted">No engineering decisions recorded yet.</p>}
        {data.items.map(row => <article key={row.id} id={`decision-${row.id}`} className="rounded-lg border border-border p-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2"><h3 className="break-words font-medium">{row.title}</h3>{row.superseded_by && <Badge>Superseded</Badge>}</div>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm">{row.decision}</p>
          <p className="mt-2 text-xs font-medium">Rationale</p><p className="whitespace-pre-wrap break-words text-sm text-muted">{row.rationale}</p>
          <p className="mt-2 break-all text-xs text-muted">{formatDateTime(row.created_at)} · Recorded by {row.created_by ?? "former member"}</p>
          {row.supersedes_id && <p className="mt-1 break-all text-xs text-muted">Revises decision {row.supersedes_id}</p>}
          {row.analysis_id && <Link className="mr-3 text-xs text-accent underline" href={`/projects/${projectId}/xray?analysis=${row.analysis_id}`}>Linked repository evidence</Link>}
          {!row.superseded_by && <Button size="sm" className="mt-2" disabled={editing} onClick={() => edit(row)}>Revise decision</Button>}
        </article>)}
        <Pager label="Engineering decisions" total={data.total} limit={data.limit} offset={offset} onChange={setOffset}/>
      </div>}</QueryState>
    </Panel>
  </section>;
}
