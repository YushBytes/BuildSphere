"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useState } from "react";
import { Copilot } from "@/components/copilot";
import { SourcePreview } from "@/components/xray/source-preview";
import { Input } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Button, ButtonLink, Panel } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
const SnapshotComparison=dynamic(() => import("@/components/xray/snapshot-comparison").then(module => module.SnapshotComparison));

export default function CodeWorkspace() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const [compare,setCompare]=useState(false);
  const analyses = useQuery({ queryKey: ["analyses", projectId], queryFn: ({ signal }) => repository.analyses(projectId, signal) });
  return <div className="space-y-4">
    <PageHeader title="Explore code" description="Read an immutable repository snapshot and inspect its extracted symbols." />
    <QueryState query={analyses}>{data => {
      const ready = itemsOf(data).filter(a => a.status === "ready");
      const analysis = ready.find(a => a.id === search.get("analysis")) ?? ready[0];
      const requestedLine = Number(search.get("line") ?? 1);
      const initialLine = Number.isSafeInteger(requestedLine) && requestedLine > 0 ? requestedLine : 1;
      return analysis ? <Workspace key={analysis.id} projectId={projectId} analysisId={analysis.id} snapshotId={analysis.snapshot_id} initialPath={search.get("file")} initialLine={initialLine} /> :
        <EmptyState title="Import a repository to explore its code" action={<ButtonLink href={`/projects/${projectId}/repository`}>Import repository</ButtonLink>} />;
    }}</QueryState>
    <Button aria-expanded={compare} onClick={() => setCompare(!compare)}>Compare repository snapshots</Button>
    {compare && <SnapshotComparison projectId={projectId}/>}
  </div>;
}

function Workspace({ projectId, analysisId, snapshotId, initialPath, initialLine }: {
  projectId: string; analysisId: string; snapshotId: string; initialPath: string | null; initialLine:number;
}) {
  const [prefix, setPrefix] = useState("");
  const [offset, setOffset] = useState(0);
  const [tabs, setTabs] = useState<string[]>(initialPath ? [initialPath] : []);
  const path = initialPath;
  const line = initialLine;
  const openTabs = [...new Set([...tabs,...(path ? [path] : [])])].slice(-8);
  const files = useQuery({
    queryKey: ["code-files", projectId, snapshotId, prefix, offset],
    queryFn: ({ signal }) => repository.files(projectId, snapshotId, { path_prefix: prefix || undefined, limit: 50, offset }, signal),
  });
  const graph = useQuery({ queryKey: ["file-symbols", projectId, analysisId,path], queryFn: ({ signal }) => repository.graph(projectId, analysisId, 2000, signal,{path_prefix:path ?? undefined}),enabled:Boolean(path) });
  const symbols = graph.data?.nodes.filter(n => n.path === path) ?? [];
  const node = symbols.find(symbol => symbol.line_start === line && symbol.kind !== "file")?.id ?? symbols.find(symbol => symbol.kind === "file")?.id;
  function open(file: string, targetLine = 1) {
    setTabs([...new Set([...openTabs,file])].slice(-8));
    const url = new URL(window.location.href);
    url.searchParams.set("analysis", analysisId);
    url.searchParams.set("file", file);
    url.searchParams.set("line",String(targetLine));
    window.history.replaceState(null, "", url);
  }
  return <div className="grid gap-4 xl:grid-cols-[230px_minmax(0,1fr)_320px]">
    <Panel title="Files">
      <Input aria-label="Filter files by path prefix" placeholder="Path starts with…" value={prefix} onChange={e => { setPrefix(e.target.value); setOffset(0); }} />
      <QueryState query={files}>{data => <div className="space-y-3">
        <ul className="mt-3 max-h-[60vh] overflow-auto">
          {data.items.map(file => <li key={file.path}><button type="button" aria-current={path === file.path ? "true" : undefined} className="w-full break-all rounded px-2 py-2 text-left font-mono text-xs hover:bg-surface-2 aria-[current=true]:text-accent" onClick={() => open(file.path)}>{file.path}</button></li>)}
        </ul>
        <div className="flex gap-2"><Button size="sm" disabled={!offset} onClick={() => setOffset(offset-50)}>Previous</Button><Button size="sm" disabled={offset+50 >= data.total} onClick={() => setOffset(offset+50)}>Next</Button></div>
        <p className="text-xs text-muted">{data.total} matching files</p>
      </div>}</QueryState>
    </Panel>
    <div className="min-w-0 space-y-3">
      <nav aria-label="Open files" className="flex gap-2 overflow-auto">{openTabs.map(file => <Button key={file} size="sm" aria-pressed={file === path} onClick={() => open(file)}>{file.split("/").at(-1)}</Button>)}</nav>
      {path ? <SourcePreview key={`${path}/${line}`} projectId={projectId} snapshotId={snapshotId} path={path} line={line} /> : <EmptyState title="Choose a file" />}
      {path && <Panel title="Symbols and relationships">
        {graph.data && graph.data.total_nodes>graph.data.nodes.length && <p className="text-xs text-muted">Symbol results are bounded to {graph.data.nodes.length} of {graph.data.total_nodes} matching nodes.</p>}
        <QueryState query={graph}>{() => <ul className="max-h-64 overflow-auto">{symbols.map(symbol => <li key={symbol.id} className="flex flex-wrap items-center gap-2 py-2 text-xs">
          <button className="text-accent underline" onClick={() => open(symbol.path ?? path ?? "",symbol.line_start ?? 1)}>{symbol.name}</button><span>{symbol.kind} · line {symbol.line_start ?? "—"}</span>
          <Link className="ml-auto underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis:analysisId,node:symbol.id})}`}>Explore dependencies</Link>
        </li>)}</ul>}</QueryState>
      </Panel>}
    </div>
    <Panel title="Ask about this code">{path ? <QueryState query={graph}>{() => <Copilot key={node ?? path} projectId={projectId} page="code" analysisId={analysisId} nodeId={node}/>}</QueryState> : <Copilot projectId={projectId} page="code" analysisId={analysisId}/>}</Panel>
  </div>;
}
