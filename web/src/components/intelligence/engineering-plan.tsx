"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import Link from "next/link";

import { Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { LoadingBlock } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { artifacts, planning, runs } from "@/lib/api/endpoints";
import type { Json } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

/**
 * The engineering plan (Phase 11): engineering_plan@1 builds a deterministic plan from an APPROVED Engineering Brief
 * snapshot. The backend refuses unapproved snapshots and re-validates the snapshot hash when the task runs; there is
 * no separate plan approval gate (the Engineering Planner agent's change proposals have their own approvals).
 */
export function EngineeringPlan({ projectId, approvedVersion }: { projectId: string; approvedVersion: number | null }) {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: ["runs", projectId, "plans"],
    queryFn: ({ signal }) => runs.list(projectId, { limit: 50 }, signal),
    refetchInterval: (q) => (q.state.data?.items.some((r) => r.workflow_type === "engineering_plan" && ["queued", "running"].includes(r.status)) ? 2500 : false),
  });
  const latest = list.data?.items.find((r) => r.workflow_type === "engineering_plan") ?? null;
  const detail = useQuery({
    queryKey: ["run", projectId, latest?.id],
    queryFn: ({ signal }) => runs.get(projectId, latest?.id as string, signal),
    enabled: Boolean(latest && latest.status === "completed"),
  });
  const task = detail.data?.tasks[0];
  const result = useQuery({
    queryKey: ["task", projectId, latest?.id, task?.id],
    queryFn: ({ signal }) => runs.task(projectId, latest?.id as string, task?.id as string, signal),
    enabled: Boolean(task),
  });
  const start = useMutation({
    mutationFn: () => planning.start(projectId, approvedVersion as number),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["runs", projectId, "plans"] }),
  });
  const plan = result.data?.result as (Json & { artifact_id?: string; plan_sha256?: string; summary?: Json }) | undefined;
  return (
    <Panel
      title="Engineering plan"
      description="A deterministic plan derived from the approved Engineering Brief snapshot, bound to its hash."
      actions={
        <Button variant="primary" size="sm" disabled={approvedVersion === null || start.isPending} onClick={() => start.mutate()}>
          <ListChecks className="size-3.5" aria-hidden /> Generate plan
        </Button>
      }
    >
      {approvedVersion === null && <p className="text-xs text-muted">Available after the Engineering Brief snapshot is approved.</p>}
      {start.error && <Notice tone="danger" title="The plan was not started">{(start.error as ApiError).detail}</Notice>}
      {list.isPending ? <LoadingBlock rows={2} /> : !latest ? (
        approvedVersion !== null && <p className="text-xs text-muted">No plan generated yet.</p>
      ) : (
        <div className="space-y-3">
          <KeyValue columns={3} items={[
            ["Status", <StatusBadge key="s" status={latest.status} />],
            ["From snapshot", latest.spec_snapshot_version ? `v${latest.spec_snapshot_version}` : "—"],
            ["Snapshot hash", <Hash key="h" value={latest.spec_snapshot_sha256} label="snapshot hash" />],
            ["Started", formatDateTime(latest.created_at)],
            ["Run", <Link key="r" className="font-mono text-xs text-accent" href={`/projects/${projectId}/workflows/${latest.id}`}>{latest.id.slice(0, 8)}</Link>],
            ["Plan hash", <Hash key="p" value={plan?.plan_sha256 ?? null} label="plan hash" />],
          ]} />
          {latest.error_code && <Notice tone="danger" title={latest.error_code}>{latest.error_message}</Notice>}
          {plan?.artifact_id && (
            <a className="text-xs text-accent" href={artifacts.contentUrl(projectId, plan.artifact_id)}>Download the plan (engineering-plan.json)</a>
          )}
        </div>
      )}
    </Panel>
  );
}
