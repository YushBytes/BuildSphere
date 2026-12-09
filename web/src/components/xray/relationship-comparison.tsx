"use client";

import {useState} from "react";
import {useQuery} from "@tanstack/react-query";
import Link from "next/link";
import {repository} from "@/lib/api/endpoints";
import {DataTable,Pager} from "@/components/ui/data";
import {Badge,Button} from "@/components/ui/primitives";
import {QueryState} from "@/components/ui/states";

export function RelationshipComparison({projectId,baseline,candidate}:{projectId:string;baseline:string;candidate:string}) {
  const [open,setOpen]=useState(false),[offset,setOffset]=useState(0);
  const changes=useQuery({queryKey:["relationship-comparison",projectId,baseline,candidate,offset],
    queryFn:({signal}) => repository.relationshipChanges(projectId,baseline,candidate,offset,signal),enabled:open});
  return <section className="my-4 space-y-3" aria-label="Architecture relationship changes">
    <Button size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>Compare extracted relationships</Button>
    {open && <QueryState query={changes}>{data => <>
      <p className="text-xs text-muted">{data.note} Analyzer {data.analyzer_version}.</p>
      <div className="flex gap-2">{Object.entries(data.counts).map(([kind,count]) => <Badge key={kind}>{kind} {count}</Badge>)}</div>
      {!data.items.length && <p className="text-sm text-muted">No extracted relationship changes on this page.</p>}
      <div tabIndex={0} role="region" aria-label="Relationship results" className="max-h-80 overflow-auto rounded border border-border"><DataTable caption="Extracted relationship changes" rows={data.items} rowKey={row => `${row.change}/${row.edge_id}`} columns={[
        {key:"change",header:"Change",cell:row => row.change},
        {key:"kind",header:"Relationship",cell:row => row.kind},
        {key:"source",header:"From",cell:row => <Link className="text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis:row.analysis_id,node:row.source_id})}`}>{row.source_path ?? row.source_name}</Link>},
        {key:"target",header:"To",cell:row => <Link className="text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams({analysis:row.analysis_id,node:row.target_id})}`}>{row.target_path ?? row.target_name}</Link>},
      ]}/></div>
      <Pager label="Extracted relationship changes" total={data.total} limit={data.limit} offset={offset} onChange={setOffset}/>
    </>}</QueryState>}
  </section>;
}
