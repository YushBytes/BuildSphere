"use client";

import {useState} from "react";
import {useQuery} from "@tanstack/react-query";
import {repository} from "@/lib/api/endpoints";
import {sourceWindowDiff} from "@/lib/source-diff";
import {DiffView} from "@/components/ui/code";
import {Button,Panel} from "@/components/ui/primitives";
import {ErrorState,LoadingBlock} from "@/components/ui/states";

export function SourceComparison({projectId,baseline,candidate,path,change}: {
  projectId:string;baseline:string;candidate:string;path:string;change:"added"|"modified"|"removed";
}) {
  const [beforeStart,setBeforeStart]=useState(1),[afterStart,setAfterStart]=useState(1);
  const before=useQuery({queryKey:["snapshot-source",projectId,baseline,path,beforeStart],
    queryFn:({signal}) => repository.source(projectId,baseline,path,beforeStart,signal),enabled:change !== "added",gcTime:0});
  const after=useQuery({queryKey:["snapshot-source",projectId,candidate,path,afterStart],
    queryFn:({signal}) => repository.source(projectId,candidate,path,afterStart,signal),enabled:change !== "removed",gcTime:0});
  const sides=[{name:"Before",query:before,absent:change === "added",start:beforeStart,set:setBeforeStart},
    {name:"After",query:after,absent:change === "removed",start:afterStart,set:setAfterStart}];
  const ready=sides.every(side => side.absent || (side.query.data && !side.query.isError));
  return <Panel title="Source changes" description="Line comparison of the selected source windows. This is not a complete Git patch; move each window independently to inspect longer files.">
    <div className="mb-3 grid gap-3 md:grid-cols-2">{sides.map(side => <div key={side.name} className="space-y-2">
      <p className="text-sm font-medium">{side.name} · {side.absent ? "File absent in this snapshot" : side.query.data ? `Lines ${side.query.data.lines.length ? side.query.data.start_line : 0}–${side.query.data.lines.length ? side.query.data.start_line+side.query.data.lines.length-1 : 0} of ${side.query.data.total_lines}` : "Source window"}</p>
      {!side.absent && <>
        {side.query.isError ? <ErrorState error={side.query.error} onRetry={() => void side.query.refetch()} compact/> : side.query.isPending ? <LoadingBlock rows={2}/> : null}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" aria-label={`Previous ${side.name.toLowerCase()} lines`} disabled={side.start<=1 || side.query.isFetching} onClick={() => side.set(Math.max(1,side.start-120))}>Previous lines</Button>
          <Button size="sm" aria-label={`Next ${side.name.toLowerCase()} lines`} disabled={!side.query.data || side.query.isError || side.query.isFetching || !side.query.data.lines.length || side.start+side.query.data.lines.length>side.query.data.total_lines} onClick={() => side.set(side.start+(side.query.data?.lines.length ?? 0))}>Next lines</Button>
        </div>
      </>}
    </div>)}</div>
    {ready && <DiffView path={path} diff={sourceWindowDiff(path,
      change === "added" ? {start_line:1,lines:[]} : before.data!,
      change === "removed" ? {start_line:1,lines:[]} : after.data!)}/>}
    {!ready && sides.some(side => !side.absent && side.query.isError) && <p className="text-xs text-muted">Comparison unavailable. Withheld or unreadable source is never treated as an empty file.</p>}
  </Panel>;
}
