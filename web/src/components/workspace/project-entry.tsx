"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, GitBranch, Network, SquareTerminal } from "lucide-react";
import Link from "next/link";
import { ButtonLink } from "@/components/ui/primitives";
import { analysisLabels, workspaceApi } from "@/lib/api/workspace";
import { SourcePreview } from "./source-preview";
import styles from "./workspace.module.css";

export function ProjectEntry({projectId}:{projectId:string}) {
  const query=useQuery({queryKey:["project-workspace",projectId],queryFn:({signal})=>workspaceApi.project(projectId,signal),refetchInterval:q=>q.state.data?.run&&["pending","running","cancelling"].includes(q.state.data.run.status)?20000:false});
  if(query.isPending)return <p role="status">Loading source and analysis context…</p>;
  if(query.isError)return <p role="alert">Source summary could not be loaded. Other project tools remain available. <button className="underline" onClick={()=>void query.refetch()}>Retry source summary</button></p>;
  const entry=query.data;
  const base = `/projects/${projectId}`;
  const analysis = entry.analysis_id ? `?analysis=${encodeURIComponent(entry.analysis_id)}` : "";
  return <section className={styles.resume} aria-label="Project source context"><div className={styles.resumeCopy}><p className={styles.context}>{analysisLabels[entry.analysis_state]??entry.analysis_state}</p><h2>{entry.source?"Explore the source":"Bring in the source"}</h2><p className={styles.description}>{entry.source?`${entry.source.file_count} source files · ${Object.keys(entry.source.languages).join(", ")||"Languages unknown"}`:"No source has been imported into this project."}</p><p className={styles.version}>{entry.source?`Latest version · ${entry.source.ref??entry.source.source_type} · ${(entry.source.commit_sha??entry.source.manifest_sha256).slice(0,12)}`:"No source version yet"}</p>
    {entry.run&&<p className={styles.small}>Latest repository workflow: {entry.run.status}{entry.run.error_code?` · ${entry.run.error_code}`:""}</p>}
    <div className={styles.actions}><ButtonLink variant="primary" href={entry.analysis_id ? `${base}/understand${analysis}` : `${base}/repository`}>{entry.analysis_id?"Understand Source":"Open repository tools"}</ButtonLink>{entry.run&&<ButtonLink href={`${base}/workflows/${entry.run.id}`}>Inspect analysis task</ButtonLink>}</div>
    <nav aria-label="Inspect this project" className={styles.sourceLinks}>
      {entry.analysis_id && <>
        <Link href={`${base}/xray${analysis}`} prefetch={false}><Network size={16} aria-hidden /> X-Ray <ArrowUpRight size={14} aria-hidden /></Link>
        <Link href={`${base}/code${analysis}`} prefetch={false}><SquareTerminal size={16} aria-hidden /> Source code <ArrowUpRight size={14} aria-hidden /></Link>
      </>}
      <Link href={`${base}/repository`} prefetch={false}><GitBranch size={16} aria-hidden /> Source versions <ArrowUpRight size={14} aria-hidden /></Link>
    </nav>
  </div><div className={styles.projectMap}><SourcePreview entry={entry}/>{entry.source && entry.preview.length>0 && <p className={styles.small}>Sampled directory structure</p>}</div></section>;
}
