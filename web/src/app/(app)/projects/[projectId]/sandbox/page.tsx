"use client";

import { useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useParams } from "next/navigation";

import { DataTable } from "@/components/ui/data";
import { PageHeader } from "@/components/ui/page";
import { Hash, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { sandbox } from "@/lib/api/endpoints";
import { formatBytes, formatDuration, relativeTime } from "@/lib/format";

export default function SandboxPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const executions = useQuery({
    queryKey: ["sandbox-executions", projectId],
    queryFn: ({ signal }) => sandbox.executions(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((j) => ["queued", "running", "preparing", "collecting"].includes(j.status)) ? 3000 : 30_000),
  });
  const workspaces = useQuery({ queryKey: ["sandbox-workspaces", projectId], queryFn: ({ signal }) => sandbox.workspaces(projectId, signal) });
  return (
    <div className="space-y-4">
      <PageHeader title="Assembly Sandbox" description="Project code runs only here: isolated containers (gVisor in production), no network, enforced resource limits, approved per exact job specification." />
      <Notice tone="info" title={<span className="inline-flex items-center gap-1.5"><ShieldCheck className="size-4" aria-hidden /> Isolation boundary</span>}>
        The control plane and this web app never execute project code. Commands are argument arrays (no shell); outputs are collected as hashed artifacts. Host environment and secrets are never exposed to jobs.
      </Notice>
      <Panel title="Executions" bodyClassName="p-0">
        <QueryState query={executions} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No sandbox executions" description="Quality Guardian, the Recovery Engine and releases create sandbox jobs." />}>
          {(d) => (
            <DataTable caption="Sandbox executions" rows={d.items} rowKey={(j) => j.id} rowHref={(j) => `/projects/${projectId}/sandbox/${j.id}`} pageSize={20}
              columns={[
                { key: "cmd", header: "Command", cell: (j) => <span className="font-mono text-xs">{j.purpose}: {j.command[0]} {j.command.length > 1 ? "…" : ""}</span> },
                { key: "status", header: "Status", cell: (j) => <StatusBadge status={j.status} /> },
                { key: "profile", header: "Runtime", cell: (j) => <span className="text-xs">{j.runtime_profile}</span>, hideBelow: "sm" },
                { key: "exit", header: "Exit", cell: (j) => <span className="tabular text-xs">{j.exit_code ?? "—"}</span>, hideBelow: "md" },
                { key: "dur", header: "Duration", cell: (j) => <span className="tabular text-xs">{formatDuration(j.duration_ms)}</span>, hideBelow: "lg" },
                { key: "src", header: "Approved by", cell: (j) => <span className="text-xs text-muted">{j.approval_source ?? (j.requires_approval ? (j.approved ? "person" : "pending") : "not required")}</span>, hideBelow: "lg" },
                { key: "when", header: "Created", cell: (j) => <span className="text-xs text-muted">{relativeTime(j.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <Panel title="Workspaces" description="Private copies of immutable snapshots, identified by revision hash" bodyClassName="p-0">
        <QueryState query={workspaces} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No workspaces" />}>
          {(d) => (
            <DataTable caption="Workspaces" rows={d.items} rowKey={(w) => w.id} pageSize={20}
              columns={[
                { key: "id", header: "Workspace", cell: (w) => <Hash value={w.id} length={8} label="workspace id" /> },
                { key: "status", header: "Status", cell: (w) => <StatusBadge status={w.status} /> },
                { key: "rev", header: "Revision", cell: (w) => <span className="text-xs">r{w.revision} · <Hash value={w.revision_sha256} label="revision hash" /></span> },
                { key: "files", header: "Files", cell: (w) => <span className="tabular text-xs">{w.file_count} · {formatBytes(w.total_bytes)}</span>, hideBelow: "md" },
                { key: "exp", header: "Expires", cell: (w) => <span className="text-xs text-muted">{w.cleaned_at ? "cleaned" : relativeTime(w.expires_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
    </div>
  );
}
