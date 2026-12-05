"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { CodeBlock } from "@/components/ui/code";
import { DataTable } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { LoadingBlock, QueryState } from "@/components/ui/states";
import { artifacts as artifactApi, sandbox } from "@/lib/api/endpoints";
import type { Json } from "@/lib/api/types";
import { formatBytes, formatDateTime, formatDuration } from "@/lib/format";

const ACTIVE = ["queued", "preparing", "running", "collecting"];

export default function SandboxJobPage() {
  const { projectId, jobId } = useParams<{ projectId: string; jobId: string }>();
  const client = useQueryClient();
  const job = useQuery({
    queryKey: ["sandbox-job", projectId, jobId],
    queryFn: ({ signal }) => sandbox.execution(projectId, jobId, signal),
    refetchInterval: (q) => (q.state.data && ACTIVE.includes(q.state.data.status) ? 2500 : false),
  });
  const done = Boolean(job.data && !ACTIVE.includes(job.data.status) && job.data.status !== "awaiting_approval");
  const logs = useQuery({ queryKey: ["sandbox-logs", projectId, jobId], queryFn: ({ signal }) => sandbox.logs(projectId, jobId, signal), enabled: done, retry: false });
  const outputs = useQuery({ queryKey: ["sandbox-artifacts", projectId, jobId], queryFn: ({ signal }) => sandbox.artifacts(projectId, jobId, signal), enabled: done });
  const [decision, setDecision] = useState<"approved" | "rejected" | "cancel" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [note, setNote] = useState("");

  return (
    <QueryState query={job}>
      {(j) => (
        <div className="space-y-4">
          <PageHeader
            title={<span className="font-mono">{j.purpose}: {j.command.join(" ")}</span>}
            status={<StatusBadge status={j.status} />}
            description={`Sandbox job ${j.id}`}
            actions={ACTIVE.includes(j.status) || j.status === "awaiting_approval" ? <Button variant="danger" onClick={() => setDecision("cancel")}>Cancel job</Button> : undefined}
          />
          {j.status === "awaiting_approval" && (
            <Notice tone="warning" title="This execution needs an approval">
              Reasons: {j.approval_reasons.join(", ")}. The approval binds to the exact job specification (image, command, limits, inputs).
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="primary" onClick={() => { setConfirmed(false); setDecision("approved"); }}>Review and approve</Button>
                <Button size="sm" onClick={() => { setConfirmed(false); setDecision("rejected"); }}>Reject</Button>
              </div>
            </Notice>
          )}
          {j.failure_code && <Notice tone="danger" title={j.failure_code}>{j.failure_message}</Notice>}
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Command identity">
              <KeyValue columns={1} items={[
                ["Image (digest-pinned)", <span key="i" className="font-mono text-xs break-all">{j.image}</span>],
                ["Arguments", <span key="c" className="font-mono text-xs break-all">{JSON.stringify(j.command)}</span>],
                ["Specification hash", <Hash key="s" value={j.spec_sha256} label="spec hash" />],
                ["Approval", j.approval_source ? `delegated: ${j.approval_source}` : j.requires_approval ? (j.approved ? "approved by a person" : "pending") : "not required"],
                ["Workflow run", <Link key="r" href={`/projects/${projectId}/workflows/${j.run_id}`} className="font-mono text-xs text-accent">{j.run_id.slice(0, 8)}</Link>],
              ]} />
            </Panel>
            <Panel title="Runtime and limits">
              <KeyValue columns={2} items={[
                ["Runtime profile", <Badge key="p" tone={j.runtime_profile === "hardened" ? "success" : j.runtime_profile === "fake" ? "incomplete" : "neutral"}>{j.runtime_profile}{j.runtime_profile === "fake" ? " (development runtime, no process)" : ""}</Badge>],
                ["Network", <Badge key="n" tone={j.network.mode === "none" ? "success" : "warning"}>{j.network.mode}</Badge>],
                ...Object.entries(j.limits).map(([k, v]) => [k.replace(/_/g, " "), String(v)] as [string, string]),
                ["Exit code", j.exit_code ?? "—"],
                ["Duration", formatDuration(j.duration_ms)],
                ["Cleanup", <StatusBadge key="cl" status={j.cleanup_status} />],
                ["Completed", formatDateTime(j.completed_at)],
              ]} />
            </Panel>
          </div>
          <Panel title="Output logs" description="Captured stdout/stderr, size-bounded">
            {!done ? <p className="text-xs text-muted">Logs are available once the job has finished.</p> : logs.isPending ? <LoadingBlock rows={3} /> : logs.isError ? <p className="text-xs text-muted">No logs were collected.</p> : <CodeBlock label="Job logs">{logs.data || "(empty)"}</CodeBlock>}
          </Panel>
          <Panel title="Collected artifacts" bodyClassName="p-0">
            {!done ? <p className="px-4 py-4 text-xs text-muted">Artifacts are collected when the job finishes.</p> : (
              <QueryState query={outputs} isEmpty={(d) => ((d.items as Json[] | undefined) ?? []).length === 0} compact>
                {(d) => (
                  <DataTable caption="Collected artifacts" rows={(d.items as Json[]) ?? []} rowKey={(a) => String(a.id)}
                    columns={[
                      { key: "t", header: "Artifact", cell: (a) => <a className="font-mono text-xs text-accent" href={artifactApi.contentUrl(projectId, String(a.id))}>{String((a.metadata as Json)?.path ?? a.artifact_type)}</a> },
                      { key: "s", header: "Stream / type", cell: (a) => String((a.metadata as Json)?.stream ?? a.media_type ?? "") },
                      { key: "z", header: "Size", cell: (a) => formatBytes(Number((a.metadata as Json)?.total_bytes ?? a.size_bytes ?? 0)), hideBelow: "sm" },
                      { key: "h", header: "SHA-256", cell: (a) => <Hash value={String(a.sha256 ?? "")} label="artifact hash" />, hideBelow: "md" },
                    ]} />
                )}
              </QueryState>
            )}
          </Panel>
          <ConfirmDialog
            open={decision !== null}
            onClose={() => setDecision(null)}
            title={decision === "cancel" ? "Cancel this sandbox job?" : decision === "approved" ? "Approve this execution" : "Reject this execution"}
            confirmLabel={decision === "cancel" ? "Cancel job" : decision === "approved" ? "Approve execution" : "Reject execution"}
            tone={decision === "approved" ? "primary" : "danger"}
            canConfirm={decision === "cancel" || confirmed}
            onConfirm={async () => {
              if (decision === "cancel") await sandbox.cancel(projectId, jobId);
              else if (decision) await sandbox.decide(projectId, jobId, { decision, spec_sha256: j.spec_sha256, note: note.trim() || undefined });
              await client.invalidateQueries({ queryKey: ["sandbox-job", projectId, jobId] });
            }}
          >
            {decision === "cancel" ? <p>The container is stopped and cleaned up. Output produced so far may be incomplete.</p> : (
              <>
                <KeyValue columns={1} items={[
                  ["Image", <span key="i" className="font-mono text-xs break-all">{j.image}</span>],
                  ["Command", <span key="c" className="font-mono text-xs break-all">{JSON.stringify(j.command)}</span>],
                  ["Network", j.network.mode],
                  ["Exact specification hash", <span key="s" className="font-mono text-xs break-all">{j.spec_sha256}</span>],
                ]} />
                <Field label="Note (optional)">{(p) => <Textarea {...p} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
                <Checkbox label="I reviewed the command, image and limits this decision applies to." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              </>
            )}
          </ConfirmDialog>
        </div>
      )}
    </QueryState>
  );
}
