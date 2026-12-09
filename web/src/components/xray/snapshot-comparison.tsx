"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import dynamic from "next/dynamic";
import type {GraphNode} from "@/lib/api/types";
import { DataTable, Pager } from "@/components/ui/data";
import { Badge, Button, Panel } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { SourceComparison } from "@/components/xray/source-comparison";
import { RelationshipComparison } from "@/components/xray/relationship-comparison";
import { repository } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";
const ProjectScene = dynamic(() => import("./scene"),{ssr:false});
const noEdges: [] = [];

export function SnapshotComparison({projectId}: {projectId: string}) {
  const snapshots = useQuery({queryKey:["snapshots",projectId], queryFn:({signal}) => repository.snapshots(projectId,signal)});
  const [baseline,setBaseline] = useState("");
  const [candidate,setCandidate] = useState("");
  const [offset,setOffset] = useState(0);
  const [path,setPath] = useState<string|null>(null);
  const [showScene,setShowScene] = useState(false);
  const comparison = useQuery({
    queryKey:["snapshot-comparison",projectId,baseline,candidate,offset],
    queryFn:({signal}) => repository.compare(projectId,baseline,candidate,offset,signal),
    enabled:Boolean(baseline && candidate),
  });
  const changeNodes = useMemo<GraphNode[]>(() => (comparison.data?.items ?? []).map(change => ({
    id:change.path,kind:"file",name:change.path.split("/").at(-1) ?? change.path,path:change.path,
    line_start:null,line_end:null,attrs:{change:change.change,before_sha256:change.before_sha256,after_sha256:change.after_sha256},
  })),[comparison.data]);
  return <Panel id="snapshot-comparison" title="Architecture Time Machine" description="Compare file inventory across immutable snapshots. Select a change to inspect its source.">
    <QueryState query={snapshots}>{data => <div className="mb-4 flex flex-wrap gap-3">
      {(["baseline","candidate"] as const).map(side => <label key={side} className="text-sm">
        {side === "baseline" ? "Before" : "After"}
        <select className="ml-2 max-w-64 rounded border border-border bg-surface-2 p-2" value={side === "baseline" ? baseline : candidate} onChange={e => {
          if (side === "baseline") setBaseline(e.target.value); else setCandidate(e.target.value);
          setOffset(0); setPath(null);
        }}><option value="">Choose snapshot</option>{itemsOf(data).map(s => <option key={s.id} value={s.id}>{s.commit_sha?.slice(0,8) ?? s.manifest_sha256.slice(0,8)} · {s.created_at}</option>)}</select>
      </label>)}
    </div>}</QueryState>
    {baseline && candidate && <QueryState query={comparison}>{data => <>
      <p className="mb-3 text-xs text-muted">{data.note}</p>
      <RelationshipComparison key={`${baseline}/${candidate}`} projectId={projectId} baseline={baseline} candidate={candidate}/>
      <div className="mb-3 flex gap-2">{Object.entries(data.counts).map(([kind,count]) => <Badge key={kind}>{kind} {count}</Badge>)}</div>
      {data.items.length > 0 && <div className="mb-4 space-y-3">
        <Button size="sm" aria-expanded={showScene} onClick={() => setShowScene(!showScene)}>Explore these changes in 3D</Button>
        {showScene && <><p className="text-xs text-muted">This scene shows changes on the current results page. Select a file to inspect both versions below.</p><ProjectScene nodes={changeNodes} edges={noEdges} selected={path} onSelect={setPath} mode="changes"/></>}
      </div>}
      <div tabIndex={0} role="region" aria-label="Changed files list" className="max-h-80 overflow-auto rounded border border-border"><DataTable caption="Snapshot changes" rows={data.items} rowKey={r => r.path} columns={[
        {key:"path",header:"File",cell:r => <Button size="sm" onClick={() => setPath(r.path)}>{r.path}</Button>},
        {key:"change",header:"Change",cell:r => r.change},
      ]} /></div>
      <Pager label="Snapshot changes" total={data.total} limit={data.limit} offset={offset} onChange={next => {setOffset(next);setPath(null);}}/>
      {path && data.items.some(item => item.path === path) && <div className="mt-4">
        <SourceComparison key={`${baseline}/${candidate}/${path}`} projectId={projectId} baseline={baseline} candidate={candidate} path={path} change={data.items.find(item => item.path === path)!.change}/>
      </div>}
    </>}</QueryState>}
  </Panel>;
}
