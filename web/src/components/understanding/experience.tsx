"use client";
import type { CodeContext } from "@/lib/api/code";
import { fromCodeContext } from "@/lib/api/guide";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, GitBranch, ScanLine } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams, usePathname } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Observatory } from "@/components/observatory/observatory";
import { Button } from "@/components/ui/primitives";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import { type Context, type Entity, type Evidence, type Job, sharedIntelligence as api } from "@/lib/api/shared-intelligence";
import { sceneFromGraph } from "@/lib/observatory/scene";
import styles from "@/app/(app)/projects/[projectId]/understand/understand.module.css";
import { workspaceApi } from "@/lib/api/workspace";
import { UnderstandingStory } from "./story";
import type { TeachingContext } from "@/lib/api/understanding";

const active = (job: Job | undefined) => job && ["pending", "running", "cancelling"].includes(job.status);

export function UnderstandingExperience({ learning = false }: { learning?: boolean }) {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const versionChoice = search.get("version") ?? "";
  const analysisChoice = search.get("analysis") ?? "";
  const destination = learning ? "learn" : "understand";
  const [visitWarning,setVisitWarning] = useState("");
  const snapshots = useQuery({
    queryKey: ["shared-versions", projectId],
    queryFn: ({ signal }) => repository.snapshots(projectId, signal),
  });
  const versions = itemsOf(snapshots.data);
  const version = versionChoice ? versions.find(v => v.id === versionChoice) : versions[0];
  const versionId = version?.id ?? "";
  useEffect(() => {
    if (versionId && !versionChoice) router.replace(`/projects/${projectId}/${destination}?version=${versionId}`, {scroll:false});
  }, [versionId, versionChoice, projectId, router, destination]);
  useEffect(() => {
    if(versionId) void workspaceApi.visit(projectId,destination,versionId,new Date().toISOString()).catch(()=>{});
  },[versionId,projectId,destination]);
  const context = useQuery({
    queryKey: ["shared-context", projectId, versionId, analysisChoice],
    queryFn: ({ signal }) => api.context(projectId, versionId, signal, analysisChoice||undefined),
    enabled: Boolean(versionId),
  });
  const detail = context.data;
  const analysisId = detail?.version.analysis_id;
  const scopedQuery = analysisId
    ? new URLSearchParams({ version: versionId, analysis: analysisId })
    : null;
  const topic = search.get("topic");
  if (scopedQuery && topic) scopedQuery.set("topic", topic);
  return (
    <div className={styles.studio}>
      <header className={styles.heading}>
        <div>
          <Link className={styles.back} href={`/projects/${projectId}/repository${detail?.version.analysis_id ? `?analysis=${detail.version.analysis_id}` : ""}`}>Repository</Link>
          <h1>{learning ? "Learn your project" : `Understand ${detail?.project_name ?? "your project"}`}</h1>
          {detail?.objective && <p>{detail.objective}</p>}
        </div>
        {versions.length > 0 && <label className={styles.version}>
          <GitBranch size={17} aria-hidden /> Source version
          <select value={version?.id ?? ""} onChange={async event => {
            const next=event.target.value;
            setVisitWarning("");
            try {await workspaceApi.visit(projectId,destination,next,new Date().toISOString());}
            catch {setVisitWarning("This source version could not be remembered. Its direct link remains available.");}
            router.replace(`/projects/${projectId}/${destination}?version=${next}`, {scroll:false});
          }}>
            {!version && <option value="" disabled>Select an authorized source version</option>}
            {versions.map(v => <option value={v.id} key={v.id}>
              {v.ref ? `${v.ref} · ` : "Archive · "}{(v.commit_sha ?? v.manifest_sha256).slice(0, 12)}
            </option>)}
          </select>
        </label>}
      </header>
      {scopedQuery && <nav aria-label="Continue with the selected source" className={styles.sourceHandoff}>
        <span>Continue with this source version</span>
        <Link href={`/projects/${projectId}/${learning ? "understand" : "learn"}?${scopedQuery}`} prefetch={false}>
          {learning ? "Understand the project" : "Open learning workspace"}
        </Link>
        <Link href={`/projects/${projectId}/code?${scopedQuery}`} prefetch={false}>Read source in Code Explorer</Link>
      </nav>}
      {visitWarning&&<p role="status">{visitWarning}</p>}
      {(snapshots.isPending || context.isFetching && !detail) && <p role="status">Loading project source…</p>}
      {(snapshots.isError || context.isError) && <p role="alert">Could not load the authorized project context.</p>}
      {snapshots.isSuccess && versions.length === 0 && <p>Import source from the repository screen to start exploring.</p>}
      {versionChoice && snapshots.isSuccess && !versions.some(v => v.id === versionChoice) && <p role="alert">The requested source version is unavailable in this project. Choose an authorized version from the repository; another version has not been substituted.</p>}
      {detail && (!detail.capabilities.semantic_graph || !detail.version.analysis_id) &&
        <p role="status">Source analysis is {detail.version.analysis_status}. A completed analysis is required.</p>}
      {detail?.capabilities.semantic_graph && detail.version.analysis_id &&
        <UnderstandingStory key={`${projectId}:${versionId}:${detail.version.analysis_id}`}
          project={projectId} version={versionId} analysis={detail.version.analysis_id} learning={learning}
          renderWorkspace={(focus, teaching) => <Inspector key={`${focus}:${teaching.topicId}`}
            project={projectId} context={detail} analysis={detail.version.analysis_id!} focusId={focus} teaching={teaching} />} />}
    </div>
  );
}

function Inspector({ project, context, analysis, focusId = "", teaching }: {
  project: string; context: Context; analysis: string; focusId?: string; teaching?: TeachingContext;
}) {
  const version = context.version.version_id;
  const [selected, setSelected] = useState(focusId);
  const [neighborhood, setNeighborhood] = useState(focusId);
  const [searchText, setSearchText] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");
  const includeContext = Boolean(teaching && !teaching.topicId.startsWith("feature:") && neighborhood === focusId);
  const focus = useRef<HTMLHeadingElement>(null);
  const graph = useQuery({
    queryKey: ["shared-semantic", project, version, analysis, neighborhood, includeContext],
    queryFn: ({ signal }) => api.semantics(project, version, analysis, signal, neighborhood || undefined, includeContext),
  });
  const searchResults = useQuery({ queryKey: ["understanding-entity-search", project, version, analysis, submittedSearch],
    queryFn: ({ signal }) => repository.graphSearch(project, analysis, submittedSearch, signal), enabled: Boolean(submittedSearch) });
  const matches = searchResults.data?.items as { id: string; name: string; path: string | null; kind: string }[] | undefined;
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
        <details className="mb-3"><summary className="min-h-11 cursor-pointer py-2 text-sm text-accent">Find an entity outside this excerpt</summary>
        <form onSubmit={event => { event.preventDefault(); setSubmittedSearch(searchText.trim()); }} className="flex flex-wrap gap-2 py-3">
          <label>Search the stored graph<input className="min-h-11 rounded border border-border bg-surface px-3" value={searchText}
            maxLength={200} minLength={1} required onChange={event => setSearchText(event.target.value)} placeholder="File, function or component" /></label>
          <Button type="submit" disabled={!searchText.trim() || searchResults.isFetching}>Find source entities</Button>
        </form>
        {searchResults.isError && <p role="alert">Source search could not be completed.</p>}
        {matches && <div aria-label="Stored graph search results" className="max-h-48 overflow-auto p-3">
          <p>{matches.length} returned matches of {String(searchResults.data?.total ?? matches.length)}. Refine the query to find other entities.</p>
          <ul>{matches.map(item => <li key={item.id}><button className="min-h-11 text-left text-accent" onClick={() => {
            setSelected(item.id); setNeighborhood(item.id); setSubmittedSearch("");
          }}>{item.name} · {item.path ?? item.kind}</button></li>)}</ul>
        </div>}
        </details>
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
        {teaching?.level === "advanced" && <section className={styles.relationships} aria-label="Potential review neighbors">
          <h3 className="py-3 font-semibold">Potential review neighbors</h3>
          <p>Incoming static relationships identify places to review after a change. They do not prove runtime impact.</p>
          <ul className={styles.branches}>{adjacent.filter(item => item.edge.to === focal.id).map(({ edge, other }) =>
            <li key={edge.id}><button onClick={() => setSelected(other.id)}>{other.name} — {edge.kind}</button></li>)}</ul>
          {!adjacent.some(item => item.edge.to === focal.id) && <p>No incoming review neighbors are present in this bounded excerpt.</p>}
        </section>}
        </section>
      <SourceInspector key={`${focal.id}:${teaching?.level}:${teaching?.purpose}:${teaching?.stepId}:${teaching?.lineHint}`} project={project} version={version} analysis={analysis} entity={focal}
        teaching={focal.id === focusId ? teaching : undefined}
        available={local.data?.available === true} checking={local.isPending} refresh={() => { void local.refetch(); }} />
      </div>
    </>
  );
}

export function SourceInspector({ project, version, analysis, entity, available, checking, refresh, teaching, relationshipId, codeContext, onEvidence, initialQuestion }: {
  project: string; version: string; analysis: string; entity: Entity; available: boolean; checking: boolean; refresh: () => void;
  teaching?: TeachingContext; relationshipId?: string; codeContext?: CodeContext; onEvidence?: (evidence:Evidence) => void; initialQuestion?:string;
}) {
  const pathname=usePathname();
  const sourceParams=useSearchParams();
  const sourceMode=["Product","Journey","Architecture"].includes(sourceParams.get("mode")??"")?sourceParams.get("mode"):null;
  const client = useQueryClient();
  const selectionSlot=["shared-explanation-selection",project,version,analysis,entity.id,teaching??null,relationshipId??null,codeContext??null];
  const remembered=client.getQueryData<{id:string;question:string;cached:boolean}>(selectionSlot);
  const [question, setQuestion] = useState(remembered?.question??teaching?.prompt ?? initialQuestion ?? "");
  const [cached, setCached] = useState(remembered?.cached??false);
  const [regenerate, setRegenerate] = useState(false);
  const [jobId, setJobId] = useState(remembered?.id??"");
  const [citation, setCitation] = useState<Evidence>();
  const sourcePanel = useRef<HTMLDivElement>(null);
  const source = useQuery({
    queryKey: ["shared-evidence", project, version, analysis, entity.id, codeContext?.source_start ?? teaching?.lineHint],
    queryFn: ({ signal }) => api.evidence(project, version, analysis, entity.id, signal, codeContext?.source_start ?? teaching?.lineHint),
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
    mutationFn: () => api.submit(project, version, analysis, entity.id, question.trim(), teaching, regenerate && available, !available, relationshipId, codeContext),
    onSuccess: value => {
      setCitation(undefined);
      client.setQueryData(["shared-job", project, version, analysis, value.id], value);
      setJobId(value.id);
      setCached(value.cached === true);
      client.setQueryData(selectionSlot,{id:value.id,question:question.trim(),cached:value.cached===true});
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
      {entity.path && <Button size="sm" className="h-auto min-h-11 whitespace-normal text-left" onClick={() => {
        const start = codeContext?.source_start, end = codeContext?.source_end;
        const selection = fromCodeContext({projectId:project,versionId:version,analysisId:analysis,path:entity.path,
          symbolId:entity.id,range:start && end ? {start,end} : null,explanationId:result ? jobId : null,
          walkthroughStepId:teaching?.stepId ?? null},pathname.split("/")[3] || "code");
        window.dispatchEvent(new CustomEvent("buildsphere:open-guide",{detail:{projectId:project,selection:{...selection,
          topic_id:teaching?.topicId,relationship_id:relationshipId,mode:sourceMode?.toLowerCase()}}}));
      }}>Discuss selected source with voice guide</Button>}
      {entity.path&&<Link className="text-sm text-accent underline" href={`/projects/${project}/code?${new URLSearchParams({analysis,version,file:entity.path,node:entity.id,line:String(source.data?.start_line??teaching?.lineHint??1),end:String(source.data?.end_line??teaching?.lineHint??1),origin:pathname.endsWith('/xray')?'xray':pathname.endsWith('/learn')?'learn':'understand',...(teaching?.topicId?{topic:teaching.topicId}:sourceParams.get("topic")?{topic:sourceParams.get("topic")!}:{}),...(sourceMode?{xray_mode:sourceMode}:{}),...(relationshipId?{relationship:relationshipId}:{})})}`}>Open in Code Explorer</Link>}
      {excerpt ? (
        <div className={styles.source} aria-label="Source excerpt" role="region" ref={sourcePanel} tabIndex={0}>
          <p>Source evidence · {excerpt.path} · {excerpt.start_line}–{excerpt.end_line}</p>
          <pre tabIndex={0} aria-label="Source code lines">{excerpt.lines.map((line, index) => `${String(excerpt.start_line + index).padStart(4)}  ${line}`).join("\n")}</pre>
        </div>
      ) : <p role="status">{source.isLoading ? "Loading source lines…" : "No verified source excerpt for this entity."}</p>}
      <form onSubmit={event => { event.preventDefault(); submit.mutate(); }}>
        <label htmlFor="source-question">Ask about this source</label>
        <textarea id="source-question" placeholder="What does this code do?" value={question}
          onChange={event => setQuestion(event.target.value)} maxLength={500} required rows={3} />
        <Button type="submit" disabled={!source.data || checking || question.trim().length < 4 || Boolean(active(job.data)) || submit.isPending}>
          {available ? "Explain with local AI" : "Find saved explanation"}
        </Button>
        {(teaching || codeContext) && <label className="flex min-h-11 items-center gap-2"><input type="checkbox" disabled={!available} checked={regenerate} onChange={event => setRegenerate(event.target.checked)} />Regenerate instead of reusing a compatible explanation</label>}
      </form>
      {!available && <p role="status">{checking ? "Checking local AI…" : "Local AI is unavailable. Source inspection is still available."}
        {!checking && <> <button onClick={refresh}>Check again</button></>}</p>}
      {active(job.data) && <div className={styles.job}>
        <p role="status">{cancel.isPending ? "Requesting cancellation…" : job.data?.status === "pending" ? "Queued" : job.data?.status === "cancelling" ? "Cancellation requested. Waiting for the terminal state…" : "Local AI is interpreting source…"}</p>
        <Button disabled={cancel.isPending || job.data?.status === "cancelling"} onClick={() => cancel.mutate()}>{cancel.isPending?"Requesting cancellation…":job.data?.status==="cancelling"?"Cancellation requested":"Cancel"}</Button>
      </div>}
      {job.data?.status === "cancelled" && <p role="status">Explanation cancelled.</p>}
      {(submit.isError || cancel.isError || job.isError || job.data?.status === "failed") && <p role="alert">
        {submit.error?.message || cancel.error?.message || job.error?.message || job.data?.error_message || "Explanation failed."}
      </p>}
      {result && <div className={styles.answer}>
        {cached && <p role="status">Reused a compatible, previously generated explanation for this source and context.</p>}
        <h3>{codeContext?.code_kind === "walkthrough" ? "Source reading steps" : result.model === null ? (result.claims.length ? "Source-confirmed answer" : "Source answer unavailable") : "AI interpretation"}</h3>
        {result.claims.map(claim => <div key={claim.id}>
          <p>{claim.text}</p>
          {claim.evidence_ids.map(id => {
            const evidence = result.evidence.find(item => item.id === id);
            return evidence && <button key={id} aria-pressed={citation?.id === id} onClick={() => {
              setCitation(evidence);
              onEvidence?.(evidence);
              sourcePanel.current?.focus();
            }}>
              {evidence.path}:{evidence.start_line}–{evidence.end_line}
            </button>;
          })}
        </div>)}
        {result.teaching&&<section aria-label="Source study guidance">{result.teaching.study_question&&<><h4>Interview study question</h4><p>{result.teaching.study_question}</p></>}<h4>General concept · reference</h4><p>{result.teaching.concept_definition}</p><h4>Read next · {result.teaching.next_action??"inspect"}</h4><p>{result.teaching.next_reading.text}</p>{result.teaching.next_reading.evidence_ids.map(id=>{const evidence=result.evidence.find(item=>item.id===id);return evidence&&<button key={id} onClick={()=>{setCitation(evidence);onEvidence?.(evidence);}}>{evidence.path}:{evidence.start_line}–{evidence.end_line}</button>;})}</section>}
        <p>{result.uncertainty}</p>
      </div>}
    </section>
  );
}
