"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { DataTable, Pager } from "@/components/ui/data";
import { Field, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { ApiError, itemsOf } from "@/lib/api/client";
import { quality, repository } from "@/lib/api/endpoints";
import { formatDateTime, relativeTime } from "@/lib/format";
import { GATE_EXPLANATION, GATE_OUTCOMES } from "@/lib/status";

const LIMIT = 25;

export default function QualityPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [offset, setOffset] = useState(0);
  const runs = useQuery({
    queryKey: ["quality-runs", projectId, offset],
    queryFn: ({ signal }) => quality.runs(projectId, { limit: LIMIT, offset }, signal),
    refetchInterval: (q) => (q.state.data?.items.some((r) => ["queued", "running"].includes(r.status)) ? 4000 : 30_000),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Quality Guardian" description="Evidence-based verification of an exact revision. The gate is decided by Quality Guardian; this interface never overrides it." />
      <Panel title="Gate outcomes" description="Five distinct outcomes; missing evidence never passes">
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {GATE_OUTCOMES.map((g) => (
            <li key={g} className="rounded-md border border-border bg-surface-2 p-2.5">
              <StatusBadge status={g} />
              <p className="mt-1.5 text-[11px] text-muted">{GATE_EXPLANATION[g]}</p>
            </li>
          ))}
        </ul>
      </Panel>
      <StartRun projectId={projectId} />
      <Panel title="Quality runs" bodyClassName="p-0">
        <QueryState query={runs} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No quality runs yet" description="Start a run on a repository snapshot above." />}>
          {(d) => (
            <>
              <DataTable caption="Quality runs" rows={d.items} rowKey={(r) => r.id} rowHref={(r) => `/projects/${projectId}/quality/${r.id}`}
                columns={[
                  { key: "when", header: "Run", cell: (r) => <span title={formatDateTime(r.created_at)}>{relativeTime(r.created_at)}</span> },
                  { key: "profile", header: "Profile", cell: (r) => <Badge>{r.profile.id}@{r.profile.version}</Badge> },
                  { key: "status", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                  { key: "gate", header: "Gate", cell: (r) => (r.gate_outcome ? <StatusBadge status={r.gate_outcome} /> : <span className="text-xs text-subtle">not decided</span>) },
                  { key: "checks", header: "Checks", cell: (r) => <span className="text-xs text-muted">{Object.entries(r.check_status_counts).map(([k, v]) => `${v} ${k}`).join(" · ")}</span>, hideBelow: "lg" },
                  { key: "approval", header: "Plan approval", cell: (r) => <span className="text-xs text-muted">{r.approval_source ? "delegated" : r.requires_approval ? (r.approved ? "approved" : "pending") : "not required"}</span>, hideBelow: "md" },
                ]} />
              <Pager label="Quality runs" total={d.total} limit={d.limit} offset={d.offset} onChange={setOffset} />
            </>
          )}
        </QueryState>
      </Panel>
    </div>
  );
}

function StartRun({ projectId }: { projectId: string }) {
  const router = useRouter();
  const client = useQueryClient();
  const snapshots = useQuery({ queryKey: ["snapshots", projectId], queryFn: ({ signal }) => repository.snapshots(projectId, signal) });
  const profiles = useQuery({ queryKey: ["quality-profiles", projectId], queryFn: ({ signal }) => quality.profiles(projectId, signal) });
  const [snapshot, setSnapshot] = useState("");
  const [profile, setProfile] = useState("standard");
  const start = useMutation({
    mutationFn: () => quality.start(projectId, { snapshot_id: snapshot, profile }),
    onSuccess: async (run) => {
      await client.invalidateQueries({ queryKey: ["quality-runs", projectId] });
      router.push(`/projects/${projectId}/quality/${run.id}`);
    },
  });
  const snaps = itemsOf(snapshots.data);
  return (
    <Panel title="Start a quality run" description="Verifies an immutable repository snapshot. Execution checks run as Assembly Sandbox jobs after the plan is approved.">
      {snapshots.isSuccess && snaps.length === 0 ? (
        <p className="text-xs text-muted">No snapshots yet. Import a repository in Project Intelligence first.</p>
      ) : (
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
          <div className="w-72"><Field label="Snapshot">{(p) => (
            <Select {...p} value={snapshot} onChange={(e) => setSnapshot(e.target.value)} required>
              <option value="">Select a snapshot</option>
              {snaps.map((s) => <option key={s.id} value={s.id}>{(s.repository_url ?? s.source_type)} · {formatDateTime(s.created_at)}</option>)}
            </Select>
          )}</Field></div>
          <div className="w-48"><Field label="Profile">{(p) => (
            <Select {...p} value={profile} onChange={(e) => setProfile(e.target.value)}>
              {(profiles.data?.items ?? [{ id: "quick" }, { id: "standard" }, { id: "comprehensive" }]).map((pr) => <option key={String(pr.id)} value={String(pr.id)}>{String(pr.title ?? pr.id)}</option>)}
            </Select>
          )}</Field></div>
          <Button type="submit" variant="primary" disabled={!snapshot || start.isPending}><Play className="size-3.5" aria-hidden /> Start run</Button>
        </form>
      )}
      {start.error && <Notice tone="danger" className="mt-3" title="The run was not started">{(start.error as ApiError).detail}</Notice>}
    </Panel>
  );
}
