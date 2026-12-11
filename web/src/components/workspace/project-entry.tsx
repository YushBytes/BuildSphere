"use client";

import { useQuery } from "@tanstack/react-query";
import { ButtonLink } from "@/components/ui/primitives";
import { analysisLabels, workspaceApi } from "@/lib/api/workspace";
import { SourcePreview } from "./source-preview";
import styles from "./workspace.module.css";

export function ProjectEntry({projectId}:{projectId:string}) {
  const query=useQuery({queryKey:["project-workspace",projectId],queryFn:({signal})=>workspaceApi.project(projectId,signal),refetchInterval:q=>q.state.data?.run&&["pending","running","cancelling"].includes(q.state.data.run.status)?20000:false});
  if(query.isPending)return <p role="status">Loading source and analysis context…</p>;
  if(query.isError)return <p role="alert">Source summary could not be loaded. Other project tools remain available. <button className="underline" onClick={()=>void query.refetch()}>Retry source summary</button></p>;
  const entry=query.data;
  return <section className={styles.resume} aria-label="Project source context"><div className={styles.resumeCopy}><p className={styles.context}>Source and analysis</p><h2>{analysisLabels[entry.analysis_state]??entry.analysis_state}</h2><p className={styles.description}>{entry.source?`${entry.source.file_count} source files · ${Object.keys(entry.source.languages).join(", ")||"Languages unknown"}`:"No source has been imported into this project."}</p><p className={styles.version}>{entry.source?`Latest version · ${entry.source.ref??entry.source.source_type} · ${(entry.source.commit_sha??entry.source.manifest_sha256).slice(0,12)}`:"No source version yet"}</p>
    {entry.run&&<p className={styles.small}>Latest repository workflow: {entry.run.status}{entry.run.error_code?` · ${entry.run.error_code}`:""}</p>}
    <div className={styles.actions}><ButtonLink variant="primary" href={`/projects/${projectId}/${entry.analysis_id?"understand":"repository"}`}>{entry.analysis_id?"Understand Source":"Open repository tools"}</ButtonLink>{entry.run&&<ButtonLink href={`/projects/${projectId}/workflows/${entry.run.id}`}>Inspect analysis task</ButtonLink>}<ButtonLink href={`/projects/${projectId}/repository`}>Source versions</ButtonLink></div>
  </div><SourcePreview entry={entry}/></section>;
}
