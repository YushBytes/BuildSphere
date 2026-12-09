"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Box, FileCode2, Network } from "lucide-react";
import Link from "next/link";
import { useTheme } from "@/components/providers";
import SpotlightCard from "@/components/vendor/react-bits/SpotlightCard";
import { ErrorState, LoadingBlock } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";

/** Actual latest ready analysis, not a simulated project health score. */
export function ProjectEvidence({projectId}:{projectId:string}) {
  const {theme}=useTheme();
  const analyses=useQuery({queryKey:["analyses",projectId],queryFn:({signal})=>repository.analyses(projectId,signal)});
  const latest=itemsOf(analyses.data).filter(a=>a.status === "ready").sort((a,b)=>b.created_at.localeCompare(a.created_at))[0];
  const graph=latest?.stats.graph;
  const counts:Record<string,unknown>=graph && typeof graph === "object" && !Array.isArray(graph) ? graph as Record<string,unknown> : {};
  const nodes=typeof counts.nodes === "number" ? counts.nodes : null;
  const edges=typeof counts.edges === "number" ? counts.edges : null;
  const kinds=counts.nodes_by_kind;
  const fileCount=kinds && typeof kinds === "object" && !Array.isArray(kinds) ? (kinds as Record<string,unknown>).file : null;
  const files=typeof fileCount === "number" ? fileCount : null;
  return <SpotlightCard className="bs-evidence" theme={theme} spotlightColor="var(--accent)" intensity={0.07} borderGlow={0.18} proximity={0} flare={false}>
    <div className="bs-evidence-header"><span>Project evidence</span><Network className="size-4" aria-hidden/></div>
    {analyses.isPending ? <LoadingBlock rows={3} label="Loading project evidence"/> : analyses.isError ? <ErrorState error={analyses.error} onRetry={()=>void analyses.refetch()} compact/> : latest ? <>
      <div className="bs-evidence-mark"><Box className="size-9" strokeWidth={1.2} aria-hidden/><span>Repository analysed</span></div>
      <h2>See how your<br/>project fits together.</h2>
      <dl className="bs-evidence-stats"><div><dt>Files</dt><dd>{files?.toLocaleString() ?? "—"}</dd></div><div><dt>Nodes</dt><dd>{nodes?.toLocaleString() ?? "—"}</dd></div><div><dt>Connections</dt><dd>{edges?.toLocaleString() ?? "—"}</dd></div></dl>
      <Link href={`/projects/${projectId}/xray?analysis=${latest.id}`} className="bs-evidence-link">Open Project X-Ray <ArrowUpRight className="size-4" aria-hidden/></Link>
      <p className="text-xs text-muted">Latest ready analysis · static source evidence</p>
    </> : <><div className="bs-evidence-mark"><FileCode2 className="size-9" strokeWidth={1.2} aria-hidden/></div><h2>Your code has<br/>a story to tell.</h2><p className="text-sm leading-6 text-muted">Import a repository to explore its structure, dependencies and source in one place.</p><Link href={`/projects/${projectId}/repository`} className="bs-evidence-link">Import your source <ArrowUpRight className="size-4" aria-hidden/></Link></>}
  </SpotlightCard>;
}
