"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable, Pager } from "@/components/ui/data";
import { Badge, Button, Panel } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { SourcePreview } from "@/components/xray/source-preview";
import { repository } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";

export function SnapshotComparison({projectId}: {projectId: string}) {
  const snapshots = useQuery({queryKey:["snapshots",projectId], queryFn:({signal}) => repository.snapshots(projectId,signal)});
  const [baseline,setBaseline] = useState("");
  const [candidate,setCandidate] = useState("");
  const [offset,setOffset] = useState(0);
  const [path,setPath] = useState<string|null>(null);
  const comparison = useQuery({
    queryKey:["snapshot-comparison",projectId,baseline,candidate,offset],
    queryFn:({signal}) => repository.compare(projectId,baseline,candidate,offset,signal),
    enabled:Boolean(baseline && candidate),
  });
  return <Panel title="Architecture Time Machine" description="Compare file inventory across immutable snapshots. Select a change to inspect its source.">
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
      <div className="mb-3 flex gap-2">{Object.entries(data.counts).map(([kind,count]) => <Badge key={kind}>{kind} {count}</Badge>)}</div>
      <DataTable caption="Snapshot changes" rows={data.items} rowKey={r => r.path} columns={[
        {key:"path",header:"File",cell:r => <Button size="sm" onClick={() => setPath(r.path)}>{r.path}</Button>},
        {key:"change",header:"Change",cell:r => r.change},
      ]} />
      <Pager label="Snapshot changes" total={data.total} limit={data.limit} offset={offset} onChange={setOffset}/>
      {path && <div className="mt-4 grid gap-3 lg:grid-cols-2">
        <SourcePreview key={`before/${baseline}/${path}`} projectId={projectId} snapshotId={baseline} path={path}/>
        <SourcePreview key={`after/${candidate}/${path}`} projectId={projectId} snapshotId={candidate} path={path}/>
      </div>}
    </>}</QueryState>}
  </Panel>;
}
