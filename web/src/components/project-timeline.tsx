"use client";

import Link from "next/link";
import type {UseQueryResult} from "@tanstack/react-query";
import type {Page} from "@/lib/api/client";
import type {AuditLog,Run} from "@/lib/api/types";
import {projectTimeline} from "@/lib/project-timeline";
import {formatDateTime,humanize} from "@/lib/format";
import {Panel,Notice} from "@/components/ui/primitives";
import {LoadingBlock} from "@/components/ui/states";

export function ProjectTimeline({projectId,audit,runs}:{projectId:string;audit:UseQueryResult<AuditLog[]>;runs:UseQueryResult<Page<Run>>}) {
  const events=projectTimeline(audit.data ?? [],runs.data?.items ?? []);
  return <Panel title="Project timeline" description="Recent recorded audit activity and workflow events, newest first." actions={<div className="flex gap-3"><Link className="text-xs text-accent underline" href={`/projects/${projectId}/activity`}>All audit records</Link><Link className="text-xs text-accent underline" href={`/projects/${projectId}/workflows`}>All workflows</Link></div>}>
    {(audit.isPending || runs.isPending) && <LoadingBlock rows={2} label="Loading recorded timeline"/>}
    {(audit.isError || runs.isError) && <Notice tone="warning">Some timeline sources could not be loaded. Available records remain visible; retry from their linked pages.</Notice>}
    <p className="mb-4 text-xs text-muted">Up to 24 events from {audit.data?.length ?? "unknown"} loaded audit records and {runs.data?.items.length ?? "unknown"} recent workflows. This is a bounded activity view.</p>
    {!events.length && !audit.isPending && !runs.isPending && !audit.isError && !runs.isError && <p className="text-sm text-muted">No recorded activity yet.</p>}
    <ol aria-label="Recorded project events" className="ml-2 space-y-4 border-l border-border pl-5">{events.map(event => <li key={event.id} className="relative min-w-0">
      <span aria-hidden className="absolute -left-[25px] top-1.5 size-2 rounded-full bg-accent"/>
      <time dateTime={new Date(event.time).toISOString()} className="text-xs tabular-nums text-muted">{formatDateTime(event.date)}</time>
      <p className="break-words text-sm"><Link className="text-accent underline" href={event.kind === "workflow" ? `/projects/${projectId}/workflows/${event.resourceId}` : `/projects/${projectId}/activity`}>{humanize(event.title)}</Link></p>
      <p className="break-words text-xs text-muted">{humanize(event.detail)}</p>
    </li>)}</ol>
  </Panel>;
}
