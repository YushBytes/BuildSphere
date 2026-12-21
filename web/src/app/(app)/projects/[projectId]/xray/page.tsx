"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { itemsOf, request } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import { sharedIntelligence } from "@/lib/api/shared-intelligence";
import { understandingApi } from "@/lib/api/understanding";
import { coreCategories, xrayRoot, xrayQuery, type Hierarchy, type Exploration, type Aggregate } from "@/lib/api/xray";
import type { GraphNode, GraphEdge } from "@/lib/api/types";
import type { Quality } from "@/lib/observatory/scene";
import { layoutXray, layoutBoundaries, type XrayMode } from "@/lib/xray-layout";
import { SourceInspector } from "@/components/understanding/experience";
import { SnapshotComparison } from "@/components/xray/snapshot-comparison";
import styles from "@/components/xray/xray.module.css";
const Canvas = dynamic(() => import("@/components/observatory/canvas"), { ssr: false, loading: () => <p role="status">Preparing spatial renderer…</p> });
const modes: XrayMode[] = ["Product", "Journey", "Architecture"];
const relationships = "CALLS,IMPORTS,DEPENDS_ON,EXPOSES,IMPLEMENTS,READS_FROM,WRITES_TO,REFERENCES";
export default function XRayPage() {
    const { projectId } = useParams<{
        projectId: string;
    }>();
    const search = useSearchParams();
    const analyses = useQuery({ queryKey: ["analyses", projectId], queryFn: ({ signal }) => repository.analyses(projectId, signal) });
    const analysisId = search.get("analysis") ?? itemsOf(analyses.data).find(a => a.status === "ready")?.id;
    const analysis = itemsOf(analyses.data).find(a => a.id === analysisId);
    if (analyses.isError)
        return <p role="alert">Permission denied or source analyses unavailable. <button onClick={() => void analyses.refetch()}>Retry</button></p>;
    if (!analysis)
        return <p role="status">{analyses.isPending ? "Loading source analyses…" : "Select a ready repository analysis to open X-Ray."} <Link href={`/projects/${projectId}/repository`}>Repository</Link></p>;
    return <Xray key={`${projectId}:${analysis.id}:${search.get("guide_cue") ? `${search.get("node")}:${search.get("relationship") ?? ""}` : "manual"}`} project={projectId} version={analysis.snapshot_id} analysis={analysis.id} versions={itemsOf(analyses.data).filter(a => a.status === "ready")}/>;
}
function Xray({ project, version, analysis, versions }: {
    project: string;
    version: string;
    analysis: string;
    versions: {
        id: string;
        snapshot_id: string;
        analyzer_version: string;
    }[];
}) {
    const params = useSearchParams();
    const mode = (modes.find(m => m === params.get("mode")) ?? "Architecture");
    const selected = params.get("node") ?? "";
    const prefix = params.get("scope") ?? "";
    const [quality, setQuality] = useState<Quality>("balanced");
    const [lens, setLens] = useState("structure");
    const [entityKind,setEntityKind]=useState("");
    const [allCategories, setAllCategories] = useState(false);
    const [examples, setExamples] = useState(false);
    const [text, setText] = useState("");
    const [query, setQuery] = useState("");
    const [list, setList] = useState(false);
    const [immersive,setImmersive]=useState(false);
    const [fullscreenNotice,setFullscreenNotice]=useState("");
    const [fault, setFault] = useState(false);
    const [generation, setGeneration] = useState(0);
    const [depth, setDepth] = useState(2);
    const [direction, setDirection] = useState("both");
    const [edgeKind, setEdgeKind] = useState(relationships);
    const [confidence, setConfidence] = useState("all");
    const [origin, setOrigin] = useState(mode === "Product" || params.get("guide_cue") ? params.get("node") ?? "" : "");
    const [target, setTarget] = useState("");
    const [aggregate, setAggregate] = useState<Aggregate | null>(null);
    const [metrics, setMetrics] = useState({ frameMs: 0, calls: 0, triangles: 0, pixelRatio: 0 });
    const [history, setHistory] = useState<string[]>([]);
    const [relationshipId, setRelationshipId] = useState(params.get("relationship") ?? "");
    const [topic, setTopic] = useState(params.get("topic") ?? "");
    const [inspectEntities, setInspectEntities] = useState(false);
    const root = xrayRoot(project, version, analysis);
    const scope = { prefix, category: allCategories ? "all" : coreCategories, include_examples: examples };
    function navigate(changes: Record<string, string>) {
        const url = new URL(window.location.href);
        url.searchParams.delete("guide_cue");
        url.searchParams.set("analysis", analysis);
        for (const [k, v] of Object.entries(changes)) {
            if (v)
                url.searchParams.set(k, v);
            else
                url.searchParams.delete(k);
        }
        window.history.replaceState(null, "", url);
    }
    function pick(id: string) {
        setRelationshipId("");
        const group = hierarchy.data?.groups.find(g => id.startsWith(g.id + ":"));
        if (group) {
            setInspectEntities(group.kind === "file_group");
            if (group.kind === "directory_group")
                drill(group.prefix);
            return;
        }
        setImmersive(false);
        setHistory(h => [...h.filter(n => n !== id), id].slice(-20));
        navigate({ node: id, relationship: "" });
    }
    function drill(next: string) { setInspectEntities(false); setOrigin(""); setTarget(""); setAggregate(null); navigate({ scope: next, node: "", relationship: "" }); }
    const snapshot=useQuery({queryKey:["xray-source-version",project,version],queryFn:({signal})=>repository.snapshot(project,version,signal)});
    const hierarchy = useQuery({ queryKey: ["xray-hierarchy", project, version, analysis, scope], queryFn: ({ signal }) => xrayQuery<Hierarchy>(root, "hierarchy", scope, signal) });
    const kinds = entityKind || (lens === "api" ? "endpoint,function,class" : lens === "persistence" ? "table,class" : lens === "dependencies" ? "dependency,file" : "file,module,class,function,endpoint,table,dependency,component");
    const entities = useQuery({ queryKey: ["xray-entities", project, version, analysis, scope, kinds, query, quality], queryFn: ({ signal }) => xrayQuery<Exploration>(root, "entities", { ...scope, kinds, search: query, limit: quality === "cinematic" ? 200 : quality === "compatibility" ? 80 : 140 }, signal) });
    const detail = useQuery({ queryKey: ["xray-detail", project, version, analysis, selected], queryFn: ({ signal }) => repository.graphNode(project, analysis, selected, signal), enabled: !!selected });
    const guideCue = params.get("guide_cue"), requestedRelationship = params.get("relationship");
    const animateGuide = params.get("guide_motion") !== "reduce";
    useEffect(() => {
        if (!guideCue || detail.data?.node.id !== selected) return;
        document.querySelector('[data-testid="observatory-canvas"]')?.scrollIntoView({block:"center",
            behavior:animateGuide && !matchMedia("(prefers-reduced-motion: reduce)").matches ? "smooth" : "instant"});
        window.dispatchEvent(new CustomEvent("buildsphere:guide-focus-applied", {detail:{node:selected,cue:guideCue,at:performance.now()}}));
    }, [guideCue,selected,requestedRelationship,detail.data,animateGuide]);
    const explore = useQuery({ queryKey: ["xray-neighborhood", project, version, analysis, origin, lens, depth, direction, edgeKind], queryFn: ({ signal }) => xrayQuery<Exploration>(root, "neighborhood", { node: origin, depth, direction: lens === "impact" ? "in" : direction, kinds: edgeKind, max_nodes: 200 }, signal), enabled: !!origin });
    const path = useQuery({ queryKey: ["xray-path", project, version, analysis, origin, target, depth], queryFn: ({ signal }) => request<Exploration>(`/v1/projects/${project}/repository/analyses/${analysis}/graph/path?${new URLSearchParams({ source: origin, target, depth: String(depth), direction: "out", edge_kinds: relationships, max_nodes: "200" })}`, { signal }), enabled: mode === "Journey" && !!origin && !!target });
    const story = useQuery({ queryKey: ["xray-understanding", project, version, analysis], queryFn: ({ signal }) => understandingApi.context(project, version, analysis, signal), enabled: mode === "Product" || mode === "Journey" });
    const availability = useQuery({ queryKey: ["local-ai", project], queryFn: ({ signal }) => sharedIntelligence.availability(project, signal), staleTime: 30000 });
    const members = useQuery({ queryKey: ["xray-aggregate", project, version, analysis, scope, aggregate], queryFn: ({ signal }) => xrayQuery<{
            items: GraphEdge[];
            total: number;
        }>(root, "aggregate-members", { ...scope, source_key: aggregate!.source, target_key: aggregate!.target, kind: aggregate!.kind }, signal), enabled: !!aggregate });
    const data = mode === "Journey" && origin && target ? path.data : origin ? explore.data : entities.data;
    const topicData = story.data?.topics.find(t => t.id === topic);
    const findings=useQuery({queryKey:["xray-findings",project,version,analysis],queryFn:({signal})=>repository.findings(project,analysis,signal),enabled:lens==="impact"});
    const nodes = useMemo(() => {
        const counts = new Map<string, number>();
        if (lens === "impact") {
            for (const finding of findings.data?.items ?? []) {
                const paths = new Set(finding.evidence.map(proof => proof.path));
                for (const path of paths) {
                    if (typeof path === "string" && path) counts.set(path, (counts.get(path) ?? 0) + 1);
                }
            }
        }
        const n = (data?.nodes ?? []).map(node => ({
            ...node,
            attrs: { ...node.attrs, findings_count: counts.get(node.path ?? "") ?? 0 },
        }));
        if (mode !== "Product" || !topicData)
            return n;
        const ids = new Set(topicData.evidence.map(e => e.symbol_id));
        return n.filter(e => ids.has(e.id) || e.id === selected);
    }, [data, mode, topicData, selected, lens, findings.data]);
    const boundaryOverview = mode === "Architecture" && lens === "structure" && !origin && !query && !inspectEntities && !entityKind;
    const journeyFound = mode === "Journey" && path.data?.status === "found";
    const layout = useMemo(() => boundaryOverview && hierarchy.data
        ? layoutBoundaries(hierarchy.data.groups, hierarchy.data.relationships, quality)
        : layoutXray(nodes, (data?.edges ?? []).filter(edge => {
            const method = (edge.evidence as { method?: string }).method;
            return confidence === "all" || (confidence === "heuristic" ? method?.includes("heuristic") : confidence === "derived" ? method === "derived" : !!method && method !== "derived" && !method.includes("heuristic"));
        }), mode, quality, selected, journeyFound),
    [boundaryOverview, hierarchy.data, nodes, data?.edges, confidence, mode, quality, selected, journeyFound]);
    const current = detail.data?.node;
    const selectedFindings = lens === "impact" && current?.path ? (findings.data?.items ?? []).filter(f => f.evidence.some(proof => proof.path === current.path)) : [];
    const pending = entities.isFetching || explore.isFetching || path.isFetching || hierarchy.isFetching;
    const error = entities.error ?? explore.error ?? path.error ?? hierarchy.error;
    return <section className={`${styles.experience} ${immersive?styles.focused:""}`} aria-label="Project X-Ray">
    <header className={styles.header}><div><p>{snapshot.data?.repository_url?.replace(/^https:\/\/github\.com\//, "").replace(/\/$/, "") ?? "Project X-Ray"}</p><h1>Software, opened up.</h1></div><div className={styles.identity}><label>Source version <select aria-label="Source version" value={analysis} onChange={e => navigate({ analysis: e.target.value, version: versions.find(item=>item.id===e.target.value)?.snapshot_id ?? "", node: "", scope: "", relationship:"", topic:"", step:"", guide_motion:"" })}>{versions.map(a => <option key={a.id} value={a.id}>{a.snapshot_id.slice(0, 8)} · {a.analyzer_version}</option>)}</select></label><code>{version.slice(0, 12)}</code><Link href={`/projects/${project}/understand?version=${version}&analysis=${analysis}${topic ? `&topic=${encodeURIComponent(topic)}` : ""}${selected ? `&node=${selected}` : ""}`}>Understand this source</Link></div></header>
    <nav className={styles.modes} aria-label="Primary X-Ray modes">{modes.map(m => <button key={m} aria-pressed={mode === m} onClick={() => { setOrigin(""); setTarget(""); navigate({ mode: m }); }}>{m}<small>{m === "Product" ? "What the source supports" : m === "Journey" ? "Follow a directed pathway" : "Reveal source anatomy"}</small></button>)}</nav>
    <div className={styles.toolbar}>
      <label>Explore <select aria-label="Explore" value={lens} onChange={e => { setLens(e.target.value); setEntityKind(""); setOrigin(""); }}><option value="structure">Source anatomy</option><option value="dependencies">Dependencies</option><option value="api">API relationships</option><option value="persistence">Persistence</option><option value="impact">Potential static impact</option></select></label>
      <form onSubmit={e => { e.preventDefault(); setQuery(text.trim()); if(mode !== "Journey")setOrigin(""); }}><label className="sr-only" htmlFor="xray-search">Search source entities</label><input id="xray-search" placeholder="Find a symbol or source path" maxLength={200} value={text} onChange={e => setText(e.target.value)}/><button>Find</button></form>
      <button onClick={() => { drill(""); setQuery(""); setText(""); setLens("structure"); setEntityKind(""); navigate({ scope: "", node: "", mode: "Architecture" }); }}>Overview</button>
      <button aria-pressed={immersive} onClick={()=>setImmersive(!immersive)}>{immersive?"Show source panels":"Focus canvas"}</button>
      <button onClick={async()=>{try{setFullscreenNotice("");if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{setFullscreenNotice("Fullscreen is unavailable. Focus canvas remains available.");}}}>Fullscreen</button>
      <button onClick={() => setInspectEntities(!inspectEntities)}>{inspectEntities ? "Source boundaries" : "Individual entities"}</button>
      <button aria-pressed={list} onClick={() => setList(!list)}>{list ? "Spatial view" : "Accessible list"}</button>
      <label>Quality <select aria-label="Quality" value={quality} onChange={e => setQuality(e.target.value as Quality)}><option value="cinematic">Cinematic</option><option value="balanced">Balanced</option><option value="compatibility">Compatibility</option></select></label>
    </div>
    {fullscreenNotice&&<p role="status">{fullscreenNotice}</p>}
    {mode === "Journey" && <div className={styles.pathControls}>
      <label>Path start <select aria-label="Path start" value={origin} onChange={e=>setOrigin(e.target.value)}><option value="">Choose a stored entity</option>{entities.data?.nodes.map(n=><option key={n.id} value={n.id}>{n.name} · {n.kind}</option>)}</select></label>
      <label>Path end <select aria-label="Path end" value={target} onChange={e=>setTarget(e.target.value)}><option value="">Choose a stored entity</option>{entities.data?.nodes.map(n=><option key={n.id} value={n.id}>{n.name} · {n.kind}</option>)}</select></label>
      <p>Directed static path, bounded to {depth} hops and 200 visited entities. Search to load another bounded endpoint page.</p>
    </div>}
    <div className={styles.workspace}>
      <aside className={styles.tree}><h2>Source boundaries</h2><nav aria-label="Source scope"><button onClick={() => drill("")}>Repository</button>{prefix.split("/").filter(Boolean).map((part, i, parts) => <button key={i} onClick={() => drill(parts.slice(0, i + 1).join("/") + "/")}>/ {part}</button>)}</nav>
        <label>Entity kind <select aria-label="Entity kind" value={entityKind} onChange={e=>setEntityKind(e.target.value)}><option value="">All kinds in lens</option>{["file","module","class","function","endpoint","table","dependency","component","interface"].map(k=><option key={k}>{k}</option>)}</select></label>
        <div className={styles.groups}>{hierarchy.data?.groups.map(g => <button key={g.id} disabled={g.kind !== "directory_group"} onClick={() => drill(g.prefix)}><span>{g.name}</span><small>{g.files} source files</small></button>)}</div>
        <label><input type="checkbox" checked={allCategories} onChange={e => { setAllCategories(e.target.checked); setAggregate(null); }}/> Include tests, docs and assets</label><label><input type="checkbox" checked={examples} onChange={e => { setExamples(e.target.checked); setAggregate(null); }}/> Include example projects</label>
        {mode === "Product" && <><h2>Source-backed candidates</h2>{story.data?.topics.filter(t => t.category === "feature").map(t => <button key={t.id} aria-pressed={topic === t.id} onClick={() => { setTopic(t.id); navigate({topic:t.id}); if (t.evidence[0]) {
        pick(t.evidence[0].symbol_id);
        setOrigin(t.evidence[0].symbol_id);
    } }}>{t.title}</button>)}<p>Inferred candidates from stored evidence; not a complete product specification.</p></>}
        {topicData && <p>{topicData.description} {topicData.limitations}</p>}
        <details><summary>Aggregate relationships</summary>{hierarchy.data?.relationships.map((e, i) => <button key={i} onClick={() => setAggregate(e)}>{e.source} → {e.target}<small>{e.kind} · {e.count} stored edges</small></button>)}<p>Derived path groups. Counts may combine different evidence methods.</p></details>
      </aside>
      <section className={styles.scene} aria-label="Source anatomy scene">
        <div className={styles.sceneHeading}><h2>{mode === "Journey" ? "Trace the source" : mode === "Product" ? "Product constellations" : "Anatomy of this version"}</h2><span>{pending ? "Updating source scope…" : boundaryOverview ? `${hierarchy.data?.loaded_files ?? 0} files grouped into ${hierarchy.data?.total_groups ?? 0} boundaries; ${layout.districts.length} displayed` : `${layout.nodes.length} displayed / ${data?.total_nodes ?? nodes.length} matching entities`}</span></div>
        {error && <p role="alert">{error.message} <button onClick={() => { void entities.refetch(); void hierarchy.refetch(); }}>Retry source scope</button></p>}
        {!list && !fault && <div className={styles.stage}><Canvas key={generation} layout={layout} selected={selected} quality={quality} pick={pick} hover={() => { }} fault={() => setFault(true)} measure={setMetrics} overviewOnResize focusCue={guideCue} focusMotion={params.get("guide_motion") !== "reduce"} relationshipId={detail.data?.edges.some(edge=>edge.id===relationshipId) ? relationshipId : undefined}/></div>}
        {(list || fault) && <div className={styles.entityList}>{fault && <p role="status">The graphics context is unavailable. All loaded source entities remain accessible. <button onClick={() => { setFault(false); setGeneration(n => n + 1); }}>Restore spatial view</button></p>}{(boundaryOverview ? layout.nodes.map(n => ({ id: n.id, name: n.label, kind: n.kind, path: null })) : nodes).map(n => <button key={n.id} aria-pressed={selected === n.id} onClick={() => pick(n.id)}><strong>{n.name}</strong><span>{n.kind} · {n.path ?? "No source path recorded"}{"attrs" in n && typeof n.attrs.findings_count === "number" && n.attrs.findings_count > 0 ? ` · ${n.attrs.findings_count} path findings in loaded page` : ""}</span></button>)}</div>}
        {!pending && !nodes.length && <p className={styles.empty}>No stored entities match this scope. Broaden the source categories or choose another boundary.</p>}
        <footer className={styles.legend}><span>◈ API boundary</span><span>▥ Source file</span><span>⬡ Symbol</span><span>▰ Data model</span><span>◎ Dependency</span><p>{boundaryOverview ? "Derived directory boundaries; one glyph per stored entity kind, not per entity. Select a boundary to drill into actual source." : "Spatial bands encode entity kinds. Height does not indicate importance, health or runtime deployment."}</p></footer>
        {mode === "Journey" && path.data?.status === "found" && <ol className={styles.pathSteps} aria-label="Directed path steps">{path.data.nodes.map((n,i)=><li key={n.id}><button onClick={()=>pick(n.id)}>{i+1}. {n.name}</button>{path.data?.edges[i]&&<span> → {path.data.edges[i].kind}</span>}</li>)}</ol>}
        <div className={styles.status} role="status">{data?.truncated ? "Bounded result · additional entities or relationships are omitted." : "Current bounded source scope"} {data?.limits_reached?.join(", ")}{path.data?.status && ` · ${path.data.status.replaceAll("_", " ")}`}</div>
      </section>
      <aside className={styles.inspector}><h2>{current?.name ?? "Follow your curiosity"}</h2>{!current ? <p>Select a source entity to reveal its relationships and evidence. Use the accessible list for keyboard exploration.</p> : <>
        <p>{current.kind} <code>{current.path ?? "No source location stored"}</code></p>
        <div className={styles.actions}><button onClick={() => setOrigin(selected)}>Explore neighborhood</button><button onClick={() => { setLens("impact"); setOrigin(selected); }}>Review potential impact</button><button onClick={() => { setOrigin(selected); navigate({ mode: "Journey" }); }}>Set pathway start</button><button disabled={!origin} onClick={() => { setTarget(selected); navigate({ mode: "Journey" }); }}>Set pathway end</button></div>
        <label>Direction <select value={direction} onChange={e => setDirection(e.target.value)}><option value="both">Both directions</option><option value="in">Incoming</option><option value="out">Outgoing</option></select></label>
        <label>Relationship kind <select value={edgeKind} onChange={e => setEdgeKind(e.target.value)}><option value={relationships}>All semantic relationships</option>{relationships.split(",").map(k => <option key={k}>{k}</option>)}</select></label>
        <label>Evidence method <select value={confidence} onChange={e => setConfidence(e.target.value)}><option value="all">All methods</option><option value="static">Static extracted</option><option value="heuristic">Heuristic</option><option value="derived">Derived</option></select></label><p>Method filters affect the displayed bounded scene; they do not upgrade evidence confidence.</p>
        <label>Traversal depth <select value={depth} onChange={e => setDepth(Number(e.target.value))}>{[1, 2, 3, 4].map(d => <option key={d}>{d}</option>)}</select></label>
        {origin && <button onClick={() => { setOrigin(""); setTarget(""); }}>Return to source scope</button>}
        {lens === "impact" && findings.isError && <p role="alert">Stored findings could not be loaded. No findings status is inferred.</p>}
        {lens === "impact" && findings.data && <p>Amber entities have findings in the loaded report page ({findings.data?.items.length??0} of {findings.data?.total??0} findings). Source findings are static indicators, not verified failures.</p>}
        {lens === "impact" && <p>Incoming static reachability identifies potential review candidates. It does not predict runtime effects or a guaranteed blast radius.</p>}
        {explore.data?.cycle_witnesses?.length ? <details><summary>Directed cycle witnesses ({explore.data.cycle_witnesses.length})</summary><p>{explore.data.cycle_scope}</p>{explore.data.cycle_witnesses.map((cycle, i) => <div key={i}>{cycle.edges.map(edge => <Relationship key={edge.id} edge={edge} nodes={explore.data!.nodes} pick={pick}/>)}</div>)}</details> : origin && explore.data ? <p>No directed cycle witness found in this bounded neighborhood. This does not establish an acyclic repository.</p> : null}
        {lens === "impact" && findings.data && <details><summary>Stored findings for this source path ({selectedFindings.length})</summary>{selectedFindings.length ? selectedFindings.map(f=><article key={f.id}><h3>{f.title}</h3><p>{f.severity} · {f.confidence} · static indicator</p><p>{f.description}</p><p>{f.recommendation}</p></article>) : <p>No matching finding in the loaded report page; this is not a complete absence-of-findings claim.</p>}</details>}
        <label>AI relationship context <select value={relationshipId} onChange={e => {setRelationshipId(e.target.value);navigate({relationship:e.target.value});}}><option value="">Selected entity</option>{detail.data?.edges.map(e => <option key={e.id} value={e.id}>{e.kind} · {e.id.slice(0, 8)}</option>)}</select></label>
        <details open><summary>Stored relationships</summary>{detail.data?.edges.map(e => <Relationship key={e.id} edge={e} nodes={[current, ...detail.data.neighbors]} pick={pick}/>)}{detail.data?.truncated && <p>Additional relationships are omitted. Use bounded neighborhood exploration.</p>}</details>
        {current.path && <SourceInspector key={`${analysis}:${current.id}:${relationshipId}`} relationshipId={relationshipId || undefined} project={project} version={version} analysis={analysis} entity={current} available={availability.data?.available === true} checking={availability.isFetching} refresh={() => void availability.refetch()}/>}
      </>}{detail.isError && <p role="alert">{detail.error.message}</p>}
        {history.length > 1 && <button onClick={() => { const prior = history.at(-2); if (prior) {
        setHistory(history.slice(0, -1));
        navigate({ node: prior });
    } }}>Previous selection</button>}
        {aggregate && <section><h3>Aggregate evidence</h3><p>{aggregate.count} stored {aggregate.kind} relationships</p>{members.data?.items.map(e => <Relationship key={e.id} edge={e} nodes={nodes} pick={pick}/>)}{members.data && members.data.total > members.data.items.length && <p>Showing the first {members.data.items.length} of {members.data.total} backing edges.</p>}{members.isError && <p role="alert">{members.error.message}</p>}</section>}
      </aside>
    </div>
    <details className={styles.diagnostics}><summary>Source coverage and rendering measurements</summary><p>{hierarchy.data?.stored_nodes} stored nodes; {hierarchy.data?.stored_edges} stored relationships. {hierarchy.data?.scope_files} inventory files in scope. {hierarchy.data?.omitted_aggregates} aggregate relationships omitted.</p><p>{metrics.calls} draw calls · {metrics.triangles} triangles · {metrics.frameMs.toFixed(1)} ms CPU render callback · DPR {metrics.pixelRatio}. This is not GPU frame time or measured FPS.</p><p>Unresolved references have no invented targets. File groups are derived from paths and do not establish running services. Source AI runs only when requested.</p></details>
    <details className={styles.diagnostics}><summary>Compare repository snapshots</summary><SnapshotComparison projectId={project}/></details>
  </section>;
}
function Relationship({ edge, nodes, pick }: {
    edge: GraphEdge;
    nodes: GraphNode[];
    pick: (id: string) => void;
}) {
    const proof = edge.evidence as {
        path?: string;
        line?: number;
        method?: string;
        support?: string;
    };
    const name = (id: string) => nodes.find(n => n.id === id)?.name ?? id;
    return <div className={styles.relationship}><button onClick={() => pick(edge.source)}>{name(edge.source)}</button><span>→ {edge.kind} →</span><button onClick={() => pick(edge.target)}>{name(edge.target)}</button><small>{proof.method ?? "Unknown method"} {proof.path ? `${proof.path}:${proof.line ?? "?"}` : "No source location recorded"} {proof.support}</small></div>;
}
