"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, GitBranch, ScanLine } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Observatory } from "@/components/observatory/observatory";
import { Button } from "@/components/ui/primitives";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import { type Context, type Entity, type Evidence, type Job, sharedIntelligence as api } from "@/lib/api/shared-intelligence";
import { sceneFromGraph } from "@/lib/observatory/scene";
import styles from "./understand.module.css";
import { workspaceApi } from "@/lib/api/workspace";

const active = (job: Job | undefined) => job && ["pending", "running", "cancelling"].includes(job.status);

export default function UnderstandPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const versionChoice = search.get("version") ?? "";
  const [visitWarning,setVisitWarning] = useState("");
  const snapshots = useQuery({
    queryKey: ["shared-versions", projectId],
    queryFn: ({ signal }) => repository.snapshots(projectId, signal),
  });
  const versions = itemsOf(snapshots.data);
  const version = versions.find(v => v.id === versionChoice) ?? versions[0];
  const versionId = version?.id ?? "";
  useEffect(() => {
    if (versionId && !versionChoice) router.replace(`/projects/${projectId}/understand?version=${versionId}`, {scroll:false});
  }, [versionId, versionChoice, projectId, router]);
  useEffect(() => {
    if(versionId) void workspaceApi.visit(projectId,"understand",versionId,new Date().toISOString()).catch(()=>{});
  },[versionId,projectId]);
  const context = useQuery({
    queryKey: ["shared-context", projectId, versionId],
    queryFn: ({ signal }) => api.context(projectId, versionId, signal),
    enabled: Boolean(versionId),
  });
  const detail = context.data;
  return (
    <div className={styles.studio}>
      <header className={styles.heading}>
        <div>
          <Link className={styles.back} href={`/projects/${projectId}/repository`}>Repository</Link>
          <h1>Understand {detail?.project_name ?? "your project"}</h1>
          {detail?.objective && <p>{detail.objective}</p>}
        </div>
        {version && <label className={styles.version}>
          <GitBranch size={17} aria-hidden /> Source version
          <select value={version.id} onChange={async event => {
            const next=event.target.value;
            setVisitWarning("");
            try {await workspaceApi.visit(projectId,"understand",next,new Date().toISOString());}
            catch {setVisitWarning("This source version could not be remembered. Its direct link remains available.");}
            router.replace(`/projects/${projectId}/understand?version=${next}`, {scroll:false});
          }}>
            {versions.map(v => <option value={v.id} key={v.id}>
              {v.ref ? `${v.ref} · ` : "Archive · "}{(v.commit_sha ?? v.manifest_sha256).slice(0, 12)}
            </option>)}
          </select>
        </label>}
      </header>
      {visitWarning&&<p role="status">{visitWarning}</p>}
      {(snapshots.isPending || context.isFetching && !detail) && <p role="status">Loading project source…</p>}
      {(snapshots.isError || context.isError) && <p role="alert">Could not load the authorized project context.</p>}
      {snapshots.isSuccess && !version && <p>Import source from the repository screen to start exploring.</p>}
      {versionChoice && versions.length > 0 && !versions.some(v => v.id === versionChoice) && <p role="status">The requested version is unavailable in this project. Showing the latest available source.</p>}
      {detail && (!detail.capabilities.semantic_graph || !detail.version.analysis_id) &&
        <p role="status">Source analysis is {detail.version.analysis_status}. A completed analysis is required.</p>}
      {detail?.capabilities.semantic_graph && detail.version.analysis_id &&
        <Inspector key={`${projectId}:${versionId}:${detail.version.analysis_id}`}
          project={projectId} context={detail} analysis={detail.version.analysis_id} />}
    </div>
  );
}

function Inspector({ project, context, analysis }: { project: string; context: Context; analysis: string }) {
  const version = context.version.version_id;
  const [selected, setSelected] = useState("");
  const focus = useRef<HTMLHeadingElement>(null);
  const graph = useQuery({
    queryKey: ["shared-semantic", project, version, analysis],
    queryFn: ({ signal }) => api.semantics(project, version, analysis, signal),
  });
  const local = useQuery({
    queryKey: ["shared-local", project],
    queryFn: ({ signal }) => api.availability(project, signal),
    refetchInterval: 15_000,
  });
  const scene = useMemo(() => sceneFromGraph(graph.data, {project, version, analysis}),
    [graph.data, project, version, analysis]);
  const [arrangement, setArrangement] = useState<"standard" | "immersive" | "focused">("standard");
  const entities = scene?.nodes.map(node => ({id: node.id, name: node.label, kind: node.kind, path: node.source?.path ?? null})) ?? [];
  const sources = entities.filter(entity => entity.path);
  const focal = entities.find(entity => entity.id === selected) ?? sources[0];
  const adjacent = scene?.edges.flatMap(edge => {
    if (edge.from !== focal?.id && edge.to !== focal?.id) return [];
    const other = entities.find(node => node.id === (edge.from === focal.id ? edge.to : edge.from));
    return other ? [{ edge, other }] : [];
  }).slice(0, 6) ?? [];
  if (graph.isPending) return <p role="status">Loading extracted software structure…</p>;
  if (graph.isError) return <p role="alert">Could not load the software structure.</p>;
  if (!scene) return <p role="alert">The software structure could not be verified for this source version.</p>;
  if (!focal) return <p>No source entities are available in this analysis.</p>;
  return (
    <>
      <div className={styles.arrangement} role="group" aria-label="Workspace layout">
        <button type="button" aria-pressed={arrangement === "standard"} onClick={() => setArrangement("standard")}>Split view</button>
        <button type="button" aria-pressed={arrangement === "immersive"} onClick={() => setArrangement("immersive")}>Scene first</button>
        <button type="button" aria-pressed={arrangement === "focused"} onClick={() => setArrangement("focused")}>Evidence first</button>
      </div>
      <div className={styles.workspace} data-layout={arrangement}>
        <section aria-labelledby="map-title" className={styles.map}>
        <div className={styles.mapHeader}>
          <h2 id="map-title">Software observatory</h2>
          <label>Find a source entity
            <select value={focal.path ? focal.id : ""} onChange={event => setSelected(event.target.value)}>
              {!focal.path && <option value="">Select source…</option>}
              {sources.map(entity => <option key={entity.id} value={entity.id}>{entity.name} · {entity.kind}</option>)}
            </select>
          </label>
        </div>
        <Observatory scene={scene} selected={focal.id} onSelect={setSelected} />
        <details className={styles.relationships}>
          <summary>Relationships for {focal.name}</summary>
          <h3 className="sr-only" tabIndex={-1} ref={focus}>Selected entity: {focal.name}</h3>
          {adjacent.length > 0 && <ul className={styles.branches}>
            {adjacent.map(({ edge, other }) =>
              <li key={edge.id}>
                <span className={styles.relation}>{edge.from === focal.id ? "Outgoing" : "Incoming"}
                  {" · "}{edge.kind.toLowerCase().replaceAll("_", " ")}
                  {" · "}{edge.provenance}</span>
                <button onClick={() => { setSelected(other.id); focus.current?.focus(); }}>
                  <span>{other.name}</span><ArrowDownRight size={17} aria-hidden />
                </button>
              </li>)}
          </ul>}
          {!adjacent.length && <p>No relationships in this analysis excerpt.</p>}
        </details>
        </section>
      <SourceInspector key={focal.id} project={project} version={version} analysis={analysis} entity={focal}
        available={local.data?.available === true} checking={local.isPending} refresh={() => { void local.refetch(); }} />
      </div>
    </>
  );
}

function SourceInspector({ project, version, analysis, entity, available, checking, refresh }: {
  project: string; version: string; analysis: string; entity: Entity; available: boolean; checking: boolean; refresh: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [jobId, setJobId] = useState("");
  const [citation, setCitation] = useState<Evidence>();
  const sourcePanel = useRef<HTMLDivElement>(null);
  const client = useQueryClient();
  const source = useQuery({
    queryKey: ["shared-evidence", project, version, analysis, entity.id],
    queryFn: ({ signal }) => api.evidence(project, version, analysis, entity.id, signal),
    enabled: Boolean(entity.path),
    retry: false,
  });
  const jobKey = ["shared-job", project, version, analysis, jobId];
  const job = useQuery({
    queryKey: jobKey,
    queryFn: ({ signal }) => api.job(project, jobId, signal),
    enabled: Boolean(jobId),
    refetchInterval: query => !query.state.data || active(query.state.data) ? 1400 : false,
  });
  const submit = useMutation({
    mutationFn: () => api.submit(project, version, analysis, entity.id, question.trim()),
    onSuccess: value => {
      setCitation(undefined);
      client.setQueryData(["shared-job", project, version, analysis, value.id], value);
      setJobId(value.id);
    },
  });
  const cancel = useMutation({
    mutationFn: () => api.cancel(project, jobId),
    onSuccess: value => client.setQueryData(jobKey, value),
  });
  const result = job.data?.version_id === version && job.data.analysis_id === analysis ? job.data.result : null;
  const excerpt = citation ?? source.data;
  return (
    <section className={styles.inspector} aria-labelledby="inspection-title">
      <header><ScanLine size={20} aria-hidden /><h2 id="inspection-title">Evidence inspector</h2></header>
      <p className={styles.path}>{entity.path ?? entity.name}</p>
      {excerpt ? (
        <div className={styles.source} aria-label="Source excerpt" role="region" ref={sourcePanel} tabIndex={0}>
          <p>Source evidence · {excerpt.path} · {excerpt.start_line}–{excerpt.end_line}</p>
          <pre>{excerpt.lines.map((line, index) => `${String(excerpt.start_line + index).padStart(4)}  ${line}`).join("\n")}</pre>
        </div>
      ) : <p role="status">{source.isLoading ? "Loading source lines…" : "No verified source excerpt for this entity."}</p>}
      <form onSubmit={event => { event.preventDefault(); submit.mutate(); }}>
        <label htmlFor="source-question">Ask about this source</label>
        <textarea id="source-question" placeholder="What does this code do?" value={question}
          onChange={event => setQuestion(event.target.value)} maxLength={500} required rows={3} />
        <Button type="submit" disabled={!source.data || !available || question.trim().length < 4 || Boolean(active(job.data)) || submit.isPending}>
          Explain with local AI
        </Button>
      </form>
      {!available && <p role="status">{checking ? "Checking local AI…" : "Local AI is unavailable. Source inspection is still available."}
        {!checking && <> <button onClick={refresh}>Check again</button></>}</p>}
      {active(job.data) && <div className={styles.job}>
        <p role="status">{job.data?.status === "pending" ? "Queued" : job.data?.status === "cancelling" ? "Cancelling…" : "Local AI is interpreting source…"}</p>
        <Button disabled={cancel.isPending || job.data?.status === "cancelling"} onClick={() => cancel.mutate()}>Cancel</Button>
      </div>}
      {job.data?.status === "cancelled" && <p role="status">Explanation cancelled.</p>}
      {(submit.isError || cancel.isError || job.isError || job.data?.status === "failed") && <p role="alert">
        {submit.error?.message || cancel.error?.message || job.error?.message || job.data?.error_message || "Explanation failed."}
      </p>}
      {result && <div className={styles.answer}>
        <h3>{result.model === null ? (result.claims.length ? "Source-confirmed answer" : "Source answer unavailable") : "AI interpretation"}</h3>
        {result.claims.map(claim => <div key={claim.id}>
          <p>{claim.text}</p>
          {claim.evidence_ids.map(id => {
            const evidence = result.evidence.find(item => item.id === id);
            return evidence && <button key={id} aria-pressed={citation?.id === id} onClick={() => {
              setCitation(evidence);
              sourcePanel.current?.focus();
            }}>
              {evidence.path}:{evidence.start_line}–{evidence.end_line}
            </button>;
          })}
        </div>)}
        <p>{result.uncertainty}</p>
      </div>}
    </section>
  );
}
