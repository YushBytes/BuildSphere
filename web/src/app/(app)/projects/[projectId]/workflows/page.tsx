"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { ReviewWorkflowBuilder } from "@/components/review-workflow-builder";

import { DataTable, Pager } from "@/components/ui/data";
import { Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { runs } from "@/lib/api/endpoints";
import { formatDateTime, formatDuration, relativeTime } from "@/lib/format";

const STATUSES = ["", "queued", "running", "waiting_approval", "succeeded", "completed", "failed", "cancelled"];
const LIMIT = 25;

export default function WorkflowsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const list = useQuery({
    queryKey: ["runs", projectId, status, offset],
    queryFn: ({ signal }) => runs.list(projectId, { status: status || undefined, limit: LIMIT, offset }, signal),
    refetchInterval: (q) => (q.state.data?.items.some((r) => ["pending", "queued", "running"].includes(r.status)) ? 4000 : 30_000),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Workflows" description="Boom runs for this project: every workflow (briefs, imports, sandbox jobs, quality, recovery, delivery, agents) is a durable run of tasks." />
      <Panel title="Review workflow builder" description="Choose checks, preview their flow, and run a durable review against actual project evidence">
        <ReviewWorkflowBuilder projectId={projectId}/>
      </Panel>
      <Panel bodyClassName="p-0">
        <div className="flex items-center gap-2 border-b border-border px-3 py-2.5 text-xs text-muted">
          <label className="flex items-center gap-2">Status
            <Select value={status} onChange={(e) => { setOffset(0); setStatus(e.target.value); }} className="w-44">
              {STATUSES.map((s) => <option key={s} value={s}>{s || "All"}</option>)}
            </Select>
          </label>
        </div>
        <QueryState query={list} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No workflow runs" description="Runs appear when you generate a brief, import a repository or start verification." />}>
          {(d) => (
            <>
              <DataTable caption="Workflow runs" rows={d.items} rowKey={(r) => r.id} rowHref={(r) => `/projects/${projectId}/workflows/${r.id}`}
                columns={[
                  { key: "wf", header: "Workflow", cell: (r) => <span className="font-mono text-xs">{r.workflow_type}@{r.workflow_version}</span> },
                  { key: "status", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                  { key: "error", header: "Failure", cell: (r) => <span className="text-xs text-danger">{r.error_code ?? ""}</span>, hideBelow: "md" },
                  { key: "dur", header: "Duration", cell: (r) => <span className="tabular text-xs">{r.started_at && r.completed_at ? formatDuration(Date.parse(r.completed_at) - Date.parse(r.started_at)) : "—"}</span>, hideBelow: "lg" },
                  { key: "created", header: "Created", cell: (r) => <span className="text-xs text-muted" title={formatDateTime(r.created_at)}>{relativeTime(r.created_at)}</span>, hideBelow: "sm" },
                ]} />
              <Pager label="Workflow runs" total={d.total} limit={d.limit} offset={d.offset} onChange={setOffset} />
            </>
          )}
        </QueryState>
      </Panel>
    </div>
  );
}
