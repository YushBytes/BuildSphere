"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { repository } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";
import { sharedIntelligence } from "@/lib/api/shared-intelligence";
import { understandingApi, type Topic, type Understanding } from "@/lib/api/understanding";
import { workspaceApi } from "@/lib/api/workspace";
import { Explain, Sources, type Scope } from "./understand-evidence";
import { MapView } from "./understand-map";
import styles from "./understand.module.css";

export function FocusedUnderstanding({ projectId: project }: { projectId: string }) {
  const router = useRouter();
  const search = useSearchParams();
  const requested = search.get("version");
  const requestedAnalysis = search.get("analysis");
  const versions = useQuery({
    queryKey: ["shared-versions", project],
    queryFn: ({signal}) => repository.snapshots(project, signal),
  });
  const choices = itemsOf(versions.data);
  const snapshot = requested === null ? choices[0] : choices.find(v => v.id === requested);
  const version = snapshot?.id ?? "";
  const context = useQuery({
    queryKey: ["shared-context",project,version,requestedAnalysis ?? ""],
    queryFn: ({signal}) => sharedIntelligence.context(project,version,signal,requestedAnalysis ?? undefined),
    enabled: !!version && requestedAnalysis !== "",
    refetchInterval: q => ["pending","running","queued","analyzing"].includes(q.state.data?.version.analysis_status ?? "") ? 3000 : false,
  });
  const current = context.data;
  const analysis = current?.version.analysis_id ?? "";
  const verified = !!current && current.version.version_id === version &&
    (requestedAnalysis === null || analysis === requestedAnalysis) &&
    current.version.manifest_sha256 === snapshot?.manifest_sha256 &&
    (!("project_id" in current) || current.project_id === project);
  const report = useQuery({
    queryKey: ["understanding",project,version,analysis],
    queryFn: ({signal}) => understandingApi.context(project,version,analysis,signal),
    enabled: verified && !!analysis && current.capabilities.semantic_graph,
  });
  const view = report.data;
  const authorized = verified && view && view.analysis_id === analysis && view.version_id === version;
  useEffect(() => {
    if (!authorized) return;
    void workspaceApi.visit(project,"understand",version,new Date().toISOString()).catch(() => {});
    if (requested === null || requestedAnalysis === null) {
      const url = new URL(window.location.href);
      url.searchParams.set("version",version);
      url.searchParams.set("analysis",analysis);
      window.history.replaceState(null,"",url);
    }
  }, [authorized,project,version,analysis,requested,requestedAnalysis]);
  const error = versions.isError ? versions : context.isError ? context : report.isError ? report : null;
  return <div className={styles.guide}>
    <div className={styles.bar}>
      <span className="fc-eyebrow">Project guide</span>
      {choices.length > 0 && <label>Version <select value={version} onChange={e =>
        router.replace(`/projects/${project}/guide?${new URLSearchParams({version:e.target.value})}`)}>
        {!snapshot && <option value="" disabled>Choose a version</option>}
        {choices.map(v => <option key={v.id} value={v.id}>{v.ref || v.source_type} · {(v.commit_sha ?? v.manifest_sha256).slice(0,10)}</option>)}
      </select></label>}
    </div>
    {error ? <p role="alert">The selected analysis could not be loaded. <button onClick={() => void error.refetch()}>Retry</button></p>
      : versions.isPending ? <p role="status">Opening your project…</p>
      : !snapshot ? <p role="alert">{requested !== null ? "The selected version is unavailable." : "No source imported yet."} <Link href={`/projects/${project}/repository`}>Open sources</Link></p>
      : requestedAnalysis === "" ? <p role="alert">Invalid analysis selection.</p>
      : context.isPending ? <p role="status">Checking the selected version…</p>
      : !verified || (view && !authorized) ? <p role="alert">Unable to verify this source version. No other version was substituted.</p>
      : !analysis || !current.capabilities.semantic_graph ? <p role="status">Source analysis is {current.version.analysis_status}. <button onClick={() => void context.refetch()}>Check again</button></p>
      : !view ? <p role="status">Reading the source analysis…</p>
      : <Guide key={JSON.stringify([project,version,analysis])} scope={{project,version,analysis}} view={view}
          name={current.project_name} startMap={search.get("view") === "architecture"}/>}
  </div>;
}

const groups = [
  ["overview","Purpose"], ["feature","Feature candidates"], ["architecture","Architecture"],
  ["technology","Technologies"], ["structure","Important files"],
] as const;

function Guide({ scope, view, name, startMap }: { scope: Scope; view: Understanding; name: string; startMap: boolean }) {
  const [chosen,setChosen] = useState("");
  const [map,setMap] = useState(startMap);
  const topics = view.topics;
  const features = topics.filter(t => t.category === "feature");
  const topic = topics.find(t => t.id === chosen) ?? topics.find(t => t.category === "overview") ?? topics[0];
  const overview = topics.find(t => t.category === "overview");
  const documents = overview?.details.documentation_excerpts;
  const firstDoc = Array.isArray(documents) ? documents.find(doc => typeof doc?.text === "string" && doc.text.trim()) : undefined;
  const intro = firstDoc?.text || overview?.description || "The source does not establish a project purpose.";
  const start = (topic?.category === "overview" ? features[0] : topic)?.evidence[0]?.symbol_id ?? topic?.evidence[0]?.symbol_id ?? "";
  const [expanded,setExpanded] = useState<string[]>([]);
  function switchMode(next: boolean) {
    setMap(next);
    const url = new URL(window.location.href);
    if (next) url.searchParams.set("view","architecture");
    else url.searchParams.delete("view");
    window.history.replaceState(null,"",url);
    document.getElementById("guide-title")?.focus();
  }
  return <>
    <div className={styles.bar}>
      <h1 id="guide-title" tabIndex={-1}>{name}</h1>
      <nav aria-label="Project sections" className={styles.bar}>
        <button aria-pressed={!map} onClick={() => switchMode(false)}>Understanding</button>
        <button aria-pressed={map} onClick={() => switchMode(true)}>Architecture</button>
      </nav>
    </div>
    {!view.analysis_current && <p role="status">This version was analyzed with an older parser.</p>}
    {map ? <MapView scope={scope} start={start}/> : <>
      <div className={styles.split}>
        <article>
          {firstDoc && <small>From the documentation · {firstDoc.path}:{firstDoc.line}</small>}
          <p className={styles.intro}>{intro}</p>
          {view.objective && <p>Project owner’s goal · {view.objective}</p>}
          {groups.map(([key,label]) => {
            const list = topics.filter(t => t.category === key);
            if (!list.length) return null;
            const visible = expanded.includes(key) ? list : list.slice(0,3);
            return <section key={key} className={styles.group}>
              <h2>{label}</h2>
              {visible.map(t => <button key={t.id} aria-pressed={topic?.id === t.id} onClick={() => {
                setChosen(t.id);
                document.getElementById("topic-detail")?.focus();
              }}><span>{t.title}</span><span aria-hidden>↗</span></button>)}
              {list.length > 3 && <button aria-expanded={expanded.includes(key)} onClick={() =>
                setExpanded(prev => prev.includes(key) ? prev.filter(v => v !== key) : [...prev,key])}>
                {visible.length === list.length ? "Show fewer" : `Show all ${list.length}`}
              </button>}
            </section>;
          })}
          {!features.length && <p>No supported feature declarations were found. Explore the available source files first.</p>}
          <details><summary>Analysis coverage</summary><p>{view.source_scope}</p>
            {view.unknowns.map(note => <p key={note}>{note}</p>)}
          </details>
        </article>
        {topic && <section tabIndex={-1} id="topic-detail" className={styles.panel}>
          <TopicDetail key={topic.id} topic={topic} scope={scope} first={features[0]} explore={() => switchMode(true)}/>
          <button className={styles.return} onClick={() => document.querySelector<HTMLElement>("article button[aria-pressed=true]")?.focus()}>Back to topics</button>
        </section>}
      </div>
    </>}
  </>;
}

function TopicDetail({ topic, first, scope, explore }: { topic: Topic; first?: Topic; scope: Scope; explore: () => void }) {
  const item = topic.evidence[0];
  const docs = topic.details.documentation_excerpts;
  const signals = topic.details.signals;
  return <>
    <small>Static analysis · {topic.basis}</small>
    <h2>{topic.title}</h2>
    {topic.category !== "overview" && <p>{topic.description}</p>}
    {Array.isArray(docs) && docs.length > 0 && <details><summary>Project documentation</summary>
      {docs.map((doc,i) => <blockquote key={i}><small>{doc.path}:{doc.line}</small><p>{doc.text}</p></blockquote>)}
    </details>}
    {typeof topic.details.possible_layer === "string" && <p>Inferred role · {topic.details.possible_layer}</p>}
    {Array.isArray(signals) && item && signals.map((signal,i) =>
      <div key={i}><p>{signal.label}</p><Sources scope={scope} items={[{ ...item,line:signal.line }]}/></div>)}
    {topic.limitations && <p>{topic.limitations}</p>}
    <Sources scope={scope} items={topic.evidence}/>
    {item && <Explain scope={scope} item={item} topic={topic}/>}
    {topic.category === "overview" && first && <p>Start with <strong>{first.title}</strong>. Follow the links to see which parts work together.</p>}
    <button className="fc-primary" onClick={explore}>Explore connections →</button>
  </>;
}
