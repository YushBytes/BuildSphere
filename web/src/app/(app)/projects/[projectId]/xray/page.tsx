"use client";

import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import { useParams, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { DataTable, TabPanel, Tabs } from "@/components/ui/data";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, ButtonLink, KeyValue, Notice, Panel } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingBlock, QueryState } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import type { GraphEdge } from "@/lib/api/types";
import { filterGraph } from "@/lib/graph-layout";
import { SourcePreview } from "@/components/xray/source-preview";
import { SnapshotComparison } from "@/components/xray/snapshot-comparison";

const GraphCanvas = dynamic(() => import("@/components/xray/graph-canvas"), { ssr: false, loading: () => <LoadingBlock rows={8} label="Loading graph view" /> });
const CodeCity = dynamic(() => import("@/components/xray/code-city"), { ssr: false, loading: () => <LoadingBlock rows={8} label="Loading code city" /> });
const ProjectScene = dynamic(() => import("@/components/xray/scene"), { ssr: false, loading: () => <LoadingBlock rows={8} label="Loading 3D scene" /> });

export default function XRayPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const analyses = useQuery({ queryKey: ["analyses", projectId], queryFn: ({ signal }) => repository.analyses(projectId, signal) });
  const analysisId = search.get("analysis") ?? itemsOf(analyses.data).find((a) => a.status === "ready")?.id ?? null;
  const graph = useQuery({ queryKey: ["graph", projectId, analysisId], queryFn: ({ signal }) => repository.graph(projectId, analysisId as string, 2000, signal), enabled: Boolean(analysisId) });
  // null = the defaults for this graph (structural containment hidden; everything stays one click away).
  const [kindChoice, setKinds] = useState<Set<string> | null>(null);
  const [edgeChoice, setEdgeKinds] = useState<Set<string> | null>(null);
  const [text, setText] = useState("");
  const selected = search.get("node");
  function setSelected(id: string) {
    const url = new URL(window.location.href);
    url.searchParams.set("node", id);
    if (analysisId) url.searchParams.set("analysis", analysisId);
    window.history.replaceState(null, "", url);
  }
  const [sourceNode, setSourceNode] = useState<string | null>(null);
  const activeAnalysis = itemsOf(analyses.data).find(a => a.id === analysisId);
  const [traverseStart, setTraverseStart] = useState("");
  const [traverseDepth, setTraverseDepth] = useState("2");
  const [traverseDirection, setTraverseDirection] = useState<"out" | "in" | "both">("both");
  const [view, setView] = useState("graph");
  const [sceneMode,setSceneMode] = useState<"city" | "network" | "architecture" | "flow" | "impact">("city");
  const stats = useQuery({ queryKey: ["graph-stats", projectId, analysisId], queryFn: ({ signal }) => repository.graphStats(projectId, analysisId as string, signal), enabled: Boolean(analysisId) });
  const kinds = useMemo(
    () => kindChoice ?? new Set(Object.keys(graph.data?.statistics.nodes_by_kind ?? {}).filter((k) => !["directory", "repository"].includes(k))),
    [kindChoice, graph.data],
  );
  const edgeKinds = useMemo(() => edgeChoice ?? new Set(Object.keys(graph.data?.statistics.edges_by_kind ?? {}).filter((k) => k !== "CONTAINS")), [edgeChoice, graph.data]);
  const filtered = useMemo(() => (graph.data ? filterGraph(graph.data.nodes, graph.data.edges, { kinds, edgeKinds, search: text }) : { nodes: [], edges: [] }), [graph.data, kinds, edgeKinds, text]);
  const detail = useQuery({ queryKey: ["graph-node", projectId, analysisId, selected], queryFn: ({ signal }) => repository.graphNode(projectId, analysisId as string, selected as string, signal), enabled: Boolean(selected && analysisId) });
  const traversal = useQuery({
    queryKey: ["graph-traverse", projectId, analysisId, traverseStart, traverseDepth, traverseDirection],
    queryFn: ({ signal }) => repository.graphTraverse(projectId, analysisId as string, { start: traverseStart, depth: Number(traverseDepth), direction: traverseDirection, max_nodes: 500 }, signal),
    enabled: Boolean(traverseStart && analysisId),
  });

  if (!analysisId && analyses.isPending) return <LoadingBlock rows={6} />;
  if (!analysisId && analyses.isError) return <ErrorState error={analyses.error} onRetry={() => void analyses.refetch()} />;
  if (!analysisId) {
    return (
      <div className="space-y-4">
        <PageHeader title="Project X-Ray" description="An evidence-backed graph of files, modules, symbols, APIs, data and dependencies." />
        <Panel><EmptyState title="No analysed repository yet" description="Import a repository in Project Intelligence; the graph is built from its analysis." action={<ButtonLink href={`/projects/${projectId}/repository`} variant="primary">Import a repository</ButtonLink>} /></Panel>
      </div>
    );
  }
  const toggle = (set: Set<string>, value: string, update: (s: Set<string>) => void) => {
    const next = new Set(set);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    update(next);
  };
  const shownNodes = traversal.data?.nodes ?? filtered.nodes;
  const shownEdges = traversal.data?.edges ?? filtered.edges;
  return (
    <div className="space-y-4">
      <PageHeader title="Project X-Ray" description="Every node and relationship comes from the analysis with its evidence (file, line, method). Nothing is added by the interface." />
      <details className="rounded-xl border border-border p-4">
        <summary className="cursor-pointer text-sm font-medium">Compare repository snapshots</summary>
        <div className="mt-4"><SnapshotComparison projectId={projectId}/></div>
      </details>
      <QueryState query={graph}>
        {(g) => (
          <div className="grid gap-4 xl:grid-cols-[260px_1fr_320px]">
            <Panel title="Filters">
              <div className="space-y-4">
                <label className="block">
                  <span className="text-xs font-medium">Search</span>
                  <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Name or path" className="mt-1" />
                </label>
                <fieldset>
                  <legend className="mb-1 text-xs font-medium">Node kinds</legend>
                  <div className="space-y-1">
                    {Object.entries(g.statistics.nodes_by_kind).map(([k, n]) => (
                      <Checkbox key={k} label={<span>{k} <span className="text-subtle">({n})</span></span>} checked={kinds.has(k)} onChange={() => toggle(kinds, k, setKinds)} />
                    ))}
                  </div>
                </fieldset>
                <fieldset>
                  <legend className="mb-1 text-xs font-medium">Relationships</legend>
                  <div className="space-y-1">
                    {Object.entries(g.statistics.edges_by_kind).map(([k, n]) => (
                      <Checkbox key={k} label={<span>{k} <span className="text-subtle">({n})</span></span>} checked={edgeKinds.has(k)} onChange={() => toggle(edgeKinds, k, setEdgeKinds)} />
                    ))}
                  </div>
                </fieldset>
                {(g.statistics.truncated as { nodes?: boolean }).nodes && <Notice tone="warning">The graph was truncated by the API; use search to focus.</Notice>}
                {traversal.data && <Notice tone={traversal.data.truncated ? "warning" : "accent"} title={`Neighbourhood · depth ${traversal.data.depth} · ${traversal.data.direction}`}>
                  {traversal.data.nodes.length} nodes and {traversal.data.edges.length} returned from the selected start node.
                  <Button size="sm" className="ml-2" onClick={() => setTraverseStart("")}>Clear exploration</Button>
                </Notice>}
                {selected && <div className="space-y-2 border-t border-border pt-3">
                  <p className="text-xs font-semibold text-fg">Explore relationships</p>
                  <Field label="Depth">{(p) => <Select {...p} value={traverseDepth} onChange={(event) => setTraverseDepth(event.target.value)}><option value="1">1 hop</option><option value="2">2 hops</option><option value="3">3 hops</option><option value="4">4 hops</option></Select>}</Field>
                  <Field label="Direction">{(p) => <Select {...p} value={traverseDirection} onChange={(event) => setTraverseDirection(event.target.value as typeof traverseDirection)}><option value="both">Both directions</option><option value="out">Outgoing</option><option value="in">Incoming</option></Select>}</Field>
                  <Button size="sm" onClick={() => setTraverseStart(selected)} disabled={traversal.isFetching}>{traversal.isFetching ? "Exploring…" : "Explore selected node"}</Button>
                  {traversal.isError && traverseStart === selected && <p role="alert" className="text-xs text-danger">{traversal.error.message}</p>}
                </div>}
              </div>
            </Panel>
            <div className="min-w-0">
              <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span className="font-medium text-fg">API graph statistics</span>
                {stats.data ? <><Badge>{String(stats.data.nodes ?? "—")} nodes</Badge><Badge>{String(stats.data.edges ?? "—")} relationships</Badge></> : stats.isError ? <span role="status">Statistics unavailable</span> : <span>Loading…</span>}
              </div>
              <Tabs label="X-Ray views" value={view} onChange={setView} tabs={[{ id: "graph", label: "Graph" }, { id: "webgl", label: "Interactive 3D" }, { id: "city", label: "3D Code City" }, { id: "nodes", label: "Nodes", count: shownNodes.length }, { id: "edges", label: "Relationships", count: shownEdges.length }]} />
              <TabPanel id={view}>
                {view === "webgl" && <div className="space-y-3">
                  <label className="block text-sm">Visualization
                    <Select value={sceneMode} onChange={e => setSceneMode(e.target.value as typeof sceneMode)}>
                      <option value="city">Code City</option><option value="network">Dependency Network</option>
                      <option value="architecture">Architecture</option><option value="flow">Static Execution Flow</option><option value="impact">Dependency Concentration</option>
                    </Select>
                  </label>
                  <ProjectScene nodes={shownNodes} edges={shownEdges} selected={selected} onSelect={setSelected} mode={sceneMode}/>
                </div>}
                {view === "city" && <CodeCity nodes={shownNodes} selected={selected} onSelect={setSelected} />}
                {view === "graph" && (shownNodes.length ? <GraphCanvas nodes={shownNodes} edges={shownEdges} selected={selected} onSelect={setSelected} /> : <EmptyState title="No nodes match the filters" />)}
                {view === "nodes" && (
                  <DataTable caption="Graph nodes" rows={shownNodes} rowKey={(n) => n.id} pageSize={50}
                    columns={[
                      { key: "name", header: "Name", cell: (n) => <button type="button" className="font-mono text-xs hover:text-accent" onClick={() => setSelected(n.id)}>{n.name}</button> },
                      { key: "kind", header: "Kind", cell: (n) => <Badge>{n.kind}</Badge> },
                      { key: "path", header: "Location", cell: (n) => <span className="font-mono text-xs text-muted">{n.path ?? "—"}{n.line_start ? `:${n.line_start}` : ""}</span>, hideBelow: "sm" },
                    ]} />
                )}
                {view === "edges" && <EdgeTable edges={shownEdges} names={new Map(g.nodes.map((n) => [n.id, n.name]))} />}
              </TabPanel>
            </div>
            <Panel title="Details" description={selected ? undefined : "Select a node in the graph or the table."}>
              {!selected ? <p className="text-xs text-muted">Nodes show their kind, location and every relationship with its evidence.</p> : (
                <QueryState query={detail}>
                  {(d) => (
                    <div className="space-y-3">
                      <KeyValue columns={1} items={[
                        ["Name", <span key="n" className="font-mono text-xs">{d.node.name}</span>],
                        ["Kind", d.node.kind],
                        ["Location", d.node.path ? `${d.node.path}${d.node.line_start ? `:${d.node.line_start}–${d.node.line_end}` : ""}` : "—"],
                        ["Support", String(d.node.attrs.support ?? "—")],
                      ]} />
                      {activeAnalysis && d.node.path && <div>
                        <ButtonLink href={`/projects/${projectId}/code?${new URLSearchParams({ analysis: analysisId as string, file: d.node.path })}`}>Open code workspace</ButtonLink>
                        <Button size="sm" aria-expanded={sourceNode === selected} onClick={() => setSourceNode(sourceNode === selected ? null : selected)}>
                          {sourceNode === selected ? "Close source" : "Open source"}
                        </Button>
                        {sourceNode === selected && <SourcePreview key={`${analysisId}/${d.node.id}`} projectId={projectId} snapshotId={activeAnalysis.snapshot_id} path={d.node.path} line={d.node.line_start ?? 1} />}
                      </div>}
                      <div>
                        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Relationships ({d.edges.length})</h3>
                        <ul className="max-h-80 space-y-1.5 overflow-y-auto">
                          {d.edges.map((e) => {
                            const other = e.source === d.node.id ? e.target : e.source;
                            const name = d.neighbors.find((n) => n.id === other)?.name ?? other;
                            return (
                              <li key={e.id} className="rounded border border-border bg-surface-2 px-2 py-1.5 text-xs">
                                <div className="flex items-center gap-1.5"><Badge>{e.kind}</Badge>{e.source === d.node.id ? "→" : "←"}<button type="button" className="truncate font-mono hover:text-accent" onClick={() => setSelected(other)}>{name}</button></div>
                                <p className="mt-0.5 font-mono text-[11px] text-subtle">{evidenceText(e)}</p>
                              </li>
                            );
                          })}
                        </ul>
                        {d.truncated && <p className="mt-1 text-[11px] text-warning">Relationships truncated by the API.</p>}
                      </div>
                    </div>
                  )}
                </QueryState>
              )}
            </Panel>
          </div>
        )}
      </QueryState>
    </div>
  );
}

function evidenceText(e: GraphEdge): string {
  const ev = e.evidence as { path?: string; line?: number; method?: string; support?: string };
  return [ev.path ? `${ev.path}${ev.line ? `:${ev.line}` : ""}` : null, ev.method, ev.support].filter(Boolean).join(" · ") || "no evidence recorded";
}

function EdgeTable({ edges, names }: { edges: GraphEdge[]; names: Map<string, string> }) {
  return (
    <DataTable caption="Graph relationships" rows={edges} rowKey={(e) => e.id} pageSize={50}
      columns={[
        { key: "src", header: "From", cell: (e) => <span className="font-mono text-xs">{names.get(e.source) ?? e.source}</span> },
        { key: "kind", header: "Relationship", cell: (e) => <Badge>{e.kind}</Badge> },
        { key: "dst", header: "To", cell: (e) => <span className="font-mono text-xs">{names.get(e.target) ?? e.target}</span> },
        { key: "ev", header: "Evidence", cell: (e) => <span className="font-mono text-[11px] text-subtle">{evidenceText(e)}</span>, hideBelow: "md" },
      ]} />
  );
}
