"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import type { Analysis, Graph } from "@/lib/api/types";
import { Button } from "@/components/ui/primitives";

export function ProjectPresentation({projectId,analysis,graph}:{projectId:string;analysis:Analysis;graph:Graph}) {
  const [open,setOpen]=useState(false);
  const [index,setIndex]=useState(0);
  const ref=useRef<HTMLDialogElement>(null);
  const titleId=useId();
  const topics=graph.nodes.filter(n => ["component","endpoint","table"].includes(n.kind)).slice(0,12);
  const slides=[
    {title:"Project architecture",kind:"Analysis overview",path:null as string|null,node:null as string|null,
      points:[`${graph.nodes.length} loaded nodes of ${graph.total_nodes} recorded nodes.`,`${graph.edges.length} loaded relationships.`,
        ...Object.entries(graph.statistics.nodes_by_kind).slice(0,8).map(([kind,count]) => `${count} ${kind} nodes in the recorded analysis.`)]},
    ...topics.map(n => ({title:n.name,kind:n.kind,path:n.path,node:n.id,
      points:graph.edges.filter(e => e.source === n.id || e.target === n.id).slice(0,6).map(e => {
        const other=graph.nodes.find(node => node.id === (e.source === n.id ? e.target : e.source));
        return `${e.source === n.id ? "Outgoing" : "Incoming"} ${e.kind}: ${other?.name ?? "node outside loaded graph"}${other?.path ? ` (${other.path})` : ""}.`;
      })})),
    {title:"Evidence and limitations",kind:"Review before presenting",path:null,node:null,points:[
      `Snapshot ${analysis.snapshot_id}.`, `Analyzer ${analysis.analyzer_version}.`,
      "These slides describe extracted static relationships. They do not establish runtime behaviour or deployment readiness.",
      "Only the loaded graph and up to twelve components, endpoints and tables are included. Follow source links to verify a claim."]},
  ];
  // Overview and limitations are always present, even for an empty graph.
  const slide=slides[Math.min(index,slides.length-1)]!;
  useEffect(() => {
    const dialog=ref.current;
    if(open && dialog && !dialog.open) dialog.showModal();
    if(!open && dialog?.open) dialog.close();
  },[open]);
  const exportNotes=() => {
    const text=`# Project presentation\n\nAnalysis: ${analysis.id}\n\n`+slides.map(s => `## ${s.title}\n\n${s.path ? `Source: ${s.path}\n\n` : ""}${s.points.map(p => `- ${p}`).join("\n")}\n`).join("\n");
    const url=URL.createObjectURL(new Blob([text],{type:"text/markdown;charset=utf-8"}));
    const link=document.createElement("a"); link.href=url; link.download=`project-presentation-${analysis.id}.md`; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url),1000);
  };
  return <>
    <Button onClick={() => {setIndex(0);setOpen(true);}}>Present project</Button>
    <dialog ref={ref} aria-labelledby={titleId} onCancel={e => {e.preventDefault();setOpen(false);}}
      onKeyDown={e => {if(e.target instanceof HTMLElement && ["INPUT","SELECT","TEXTAREA"].includes(e.target.tagName)) return;
        if(e.key === "ArrowRight") {e.preventDefault();setIndex(i => Math.min(slides.length-1,i+1));}
        if(e.key === "ArrowLeft") {e.preventDefault();setIndex(i => Math.max(0,i-1));}
      }} className="m-auto h-[min(820px,95dvh)] w-[min(1200px,96vw)] rounded-xl border border-border-strong bg-surface p-0 text-fg shadow-2xl">
      {open && <div className="flex h-full flex-col">
        <header className="flex flex-wrap items-center gap-3 border-b border-border p-4">
          <h2 id={titleId} className="mr-auto text-sm font-semibold">Project presentation</h2>
          <Button size="sm" onClick={exportNotes}>Download speaker notes</Button>
          <Button size="sm" onClick={() => setOpen(false)}>Close presentation</Button>
        </header>
        <section className="flex-1 overflow-auto p-5 sm:p-12" aria-label="Current slide" tabIndex={0}>
          <p className="mb-4 text-sm text-accent">{slide.kind}</p>
          <h3 className="break-words text-3xl font-semibold sm:text-5xl">{slide.title}</h3>
          <ul className="my-8 space-y-4 text-base sm:text-xl">{slide.points.length ? slide.points.map((point,i) => <li className="border-l-2 border-accent pl-4" key={i}>{point}</li>) : <li>No relationships for this topic are present in the loaded graph.</li>}</ul>
          {slide.path && <p className="break-all text-sm text-muted">Source: {slide.path}</p>}
          {slide.node && <div className="mt-4 flex flex-wrap gap-4 text-sm">
            <Link className="text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis:analysis.id,node:slide.node})}`}>Inspect in X-Ray</Link>
            {slide.path && <Link className="text-accent underline" href={`/projects/${projectId}/code?${new URLSearchParams({analysis:analysis.id,file:slide.path})}`}>Verify source</Link>}
          </div>}
        </section>
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border p-4">
          <Button disabled={index === 0} onClick={() => setIndex(i => Math.max(0,i-1))}>Previous slide</Button>
          <p role="status" className="text-sm text-muted">Slide {index+1} of {slides.length}</p>
          <Button disabled={index === slides.length-1} onClick={() => setIndex(i => Math.min(slides.length-1,i+1))}>Next slide</Button>
        </footer>
      </div>}
    </dialog>
  </>;
}
