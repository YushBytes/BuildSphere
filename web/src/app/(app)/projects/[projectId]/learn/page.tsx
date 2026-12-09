"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import Link from "next/link";
import { Copilot } from "@/components/copilot";
import { ProjectPresentation } from "@/components/project-presentation";
import { useSession } from "@/components/providers";
import { Button, ButtonLink, Panel } from "@/components/ui/primitives";
import { QueryState, EmptyState } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import type { Analysis, Graph } from "@/lib/api/types";
import { usePreference } from "@/lib/storage";

export default function LearningPage() {
  const {projectId} = useParams<{projectId: string}>();
  const analyses = useQuery({queryKey:["analyses",projectId],queryFn:({signal}) => repository.analyses(projectId,signal)});
  const [choice,setChoice] = useState("");
  return <div className="space-y-4">
    <h1 className="text-2xl font-semibold">Learn your project</h1>
    <QueryState query={analyses}>{data => {
      const ready = itemsOf(data).filter(a => a.status === "ready");
      const analysis = ready.find(a => a.id === choice) ?? ready[0];
      if (!analysis) return <EmptyState title="Import a repository to begin learning" action={<ButtonLink href={`/projects/${projectId}/repository`}>Import repository</ButtonLink>}/>;
      return <>
        <label className="text-sm">Repository version <select value={analysis.id} onChange={e => setChoice(e.target.value)} className="rounded border border-border bg-surface p-2">{ready.map(a => <option key={a.id} value={a.id}>{a.created_at}</option>)}</select></label>
        <LearningJourney key={analysis.id} projectId={projectId} analysis={analysis}/>
      </>;
    }}</QueryState>
  </div>;
}

function LearningJourney({projectId,analysis}: {projectId:string;analysis:Analysis}) {
  const graph = useQuery({queryKey:["graph",projectId,analysis.id],queryFn:({signal}) => repository.graph(projectId,analysis.id,2000,signal)});
  return <QueryState query={graph}>{data => <Lessons projectId={projectId} analysis={analysis} graph={data}/>}</QueryState>;
}

function Lessons({projectId,analysis,graph}: {projectId:string;analysis:Analysis;graph:Graph}) {
  const {session} = useSession();
  const topics = graph.nodes.filter(n => ["component","endpoint","table","class","function"].includes(n.kind)).slice(0,24);
  const [selected,setSelected] = useState(topics[0]?.id ?? "");
  const [level,setLevel] = useState("beginner");
  const [progress,setProgress] = usePreference(`bs.learning.${session?.userId}.${projectId}.${analysis.id}`);
  const completed = new Set((progress ?? "").split(",").filter(Boolean));
  const topic = topics.find(n => n.id === selected);
  const relationship = graph.edges.find(e => e.source === selected && e.kind !== "CONTAINS" && graph.nodes.some(n => n.id === e.target));
  const [answer,setAnswer] = useState<string|null>(null);
  const correct = graph.nodes.find(n => n.id === relationship?.target);
  const options = correct ? [correct,...graph.nodes.filter(n => n.id !== correct.id && n.kind === correct.kind).slice(0,3)].sort((a,b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id)) : [];
  return <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
    <Panel title="Your learning roadmap" description={`${topics.filter(t => completed.has(t.id)).length} of ${topics.length} topics marked reviewed`}>
      <div className="mb-3"><ProjectPresentation projectId={projectId} analysis={analysis} graph={graph}/></div>
      <p className="mb-3 text-xs text-muted">Topics come from the selected analysis. Review status is saved in this browser for your identity and version.</p>
      <ol className="max-h-48 space-y-1 overflow-auto lg:max-h-[65vh]">{topics.map(t => <li key={t.id}><Button className="w-full justify-start overflow-hidden" size="sm" aria-pressed={selected === t.id} onClick={() => {setSelected(t.id);setAnswer(null);}}>{completed.has(t.id) ? "✓ " : ""}{t.name}</Button></li>)}</ol>
    </Panel>
    {topic ? <div className="min-w-0 space-y-4">
      <Panel title={topic.name} description={`${topic.kind} · ${topic.path ?? "Architecture component"}`}>
        <label className="text-sm">Explanation level <select className="rounded border border-border bg-surface-2 p-2" value={level} onChange={e => setLevel(e.target.value)}>{["beginner","intermediate","advanced"].map(l => <option key={l}>{l}</option>)}</select></label>
        <div className="mt-3 flex flex-wrap gap-3">
          <Link className="text-sm text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis:analysis.id,node:topic.id})}`}>Explore dependencies</Link>
          {topic.path && <Link className="text-sm text-accent underline" href={`/projects/${projectId}/code?${new URLSearchParams({analysis:analysis.id,file:topic.path})}`}>Read source</Link>}
          <Button size="sm" onClick={() => {
            const next = new Set(completed);
            if (next.has(topic.id)) next.delete(topic.id); else next.add(topic.id);
            setProgress([...next].join(","));
          }}>{completed.has(topic.id) ? "Mark unread" : "Mark reviewed"}</Button>
        </div>
      </Panel>
      {relationship && correct && <Panel title="Check your understanding">
        <p className="mb-3 text-sm">Which component has the extracted {relationship.kind} relationship from {topic.name}?</p>
        <div className="flex flex-wrap gap-2">{options.map(option => <Button key={option.id} onClick={() => setAnswer(option.id)} aria-pressed={answer === option.id}>{option.name}</Button>)}</div>
        {answer && <p role="status" className="mt-3 text-sm">{answer === correct.id ? "Correct." : `The analysis records ${correct.name}.`} This relationship comes from static analysis. Inspect its evidence in X-Ray.</p>}
      </Panel>}
      <Panel title="Discuss and practise"><Copilot key={`${topic.id}/${level}`} projectId={projectId} page="learn" analysisId={analysis.id} nodeId={topic.id} suggestions={[
        `Explain ${topic.name} for a ${level} learner and cite source evidence.`,
        `Ask me an interview question about ${topic.name}. Wait for my answer.`,
        `Help me demonstrate ${topic.name} and explain its role in this project.`,
      ]}/></Panel>
    </div> : <EmptyState title="This analysis has no supported learning topics yet"/>}
  </div>;
}
