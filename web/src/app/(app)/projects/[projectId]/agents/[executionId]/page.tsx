"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { JsonView } from "@/components/ui/code";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { agents } from "@/lib/api/endpoints";
import type { AgentApproval } from "@/lib/api/types";
import { formatCost, formatDateTime, formatDuration, formatNumber } from "@/lib/format";

export default function AgentExecutionPage() {
  const { projectId, executionId } = useParams<{ projectId: string; executionId: string }>();
  const client = useQueryClient();
  const execution = useQuery({
    queryKey: ["agent-execution", projectId, executionId],
    queryFn: ({ signal }) => agents.execution(projectId, executionId, signal),
    refetchInterval: (q) => (q.state.data && ["queued", "running", "awaiting_approval"].includes(q.state.data.status) ? 3000 : false),
  });
  const active = !execution.data || ["queued", "running", "awaiting_approval"].includes(execution.data.status);
  const actions = useQuery({ queryKey: ["agent-actions", projectId, executionId, execution.data?.status], queryFn: ({ signal }) => agents.actions(projectId, executionId, signal), refetchInterval: active ? 3000 : false });
  const approvals = useQuery({ queryKey: ["agent-approvals", projectId, executionId, execution.data?.status], queryFn: ({ signal }) => agents.approvals(projectId, executionId, signal), refetchInterval: active ? 3000 : false });
  const [deciding, setDeciding] = useState<{ approval: AgentApproval; decision: "approved" | "rejected" } | null>(null);
  const [confirmed, setConfirmed] = useState(false);

  return (
    <QueryState query={execution}>
      {(e) => (
        <div className="space-y-4">
          <PageHeader title={<span className="font-mono">{e.agent_id}@{e.agent_version}</span>} status={<StatusBadge status={e.status} />} description={`Execution ${e.execution_id}`} />
          <Notice tone="info">{active ? "Activity refreshes every three seconds." : "Execution has ended. The recorded activity below is retained."} Open the linked workflow to inspect prerequisites, attempts and cancellation controls.</Notice>
          {e.error_code && <Notice tone="danger" title={e.error_code}>{e.error_message}</Notice>}
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Execution">
              <KeyValue columns={1} items={[
                ["Completion", e.completion_reason ?? "—"],
                ["Steps used", e.steps_used],
                ["Requests", e.usage.requests],
                ["Tokens (metered)", formatNumber(e.usage.tokens)],
                ["Cost", formatCost(e.usage.cost_micros, e.usage.cost_micros > 0)],
                ["Workflow run", <Link key="r" href={`/projects/${projectId}/workflows/${e.run_id}`} className="font-mono text-xs text-accent">{e.run_id.slice(0, 8)}</Link>],
                ["Completed", formatDateTime(e.completed_at)],
              ]} />
            </Panel>
            <Panel title="Output" description="Model-generated, validated against the agent's output schema and evidence rules" className="lg:col-span-2">
              {e.output ? (
                <>
                  <div className="mb-2 flex flex-wrap gap-2">
                    <Badge tone="accent">Model-generated proposal</Badge>
                    {"approves" in e.output && <Badge tone="neutral">approves: {String(e.output.approves)} (agents cannot approve)</Badge>}
                  </div>
                  <JsonView value={e.output} label="Agent output" />
                </>
              ) : <p className="text-xs text-muted">No accepted output.</p>}
            </Panel>
          </div>
          <QueryState query={approvals} compact>
            {(a) => a.items.length > 0 ? (
              <Panel title="Tool approvals" description="Operations that need a person before the agent may continue">
                <ul className="space-y-2">
                  {a.items.map((ap) => (
                    <li key={ap.id} className="rounded-md border border-border bg-surface-2 p-3 text-[13px]">
                      <div className="flex flex-wrap items-center gap-2"><StatusBadge status={ap.status} /><span className="font-mono text-xs">{String(ap.tool ?? "")}</span><Hash value={ap.operation_sha256} label="operation hash" />{ap.expires_at && <span className="text-xs text-muted">expires {formatDateTime(ap.expires_at)}</span>}</div>
                      {ap.status === "pending" && (
                        <div className="mt-2 flex gap-2">
                          <Button size="sm" variant="primary" onClick={() => { setConfirmed(false); setDeciding({ approval: ap, decision: "approved" }); }}>Review and approve</Button>
                          <Button size="sm" onClick={() => { setConfirmed(false); setDeciding({ approval: ap, decision: "rejected" }); }}>Reject</Button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : null}
          </QueryState>
          <Panel title="Steps and tool calls" description="What the agent did, as recorded by the runtime. Tool results are the evidence the agent saw." bodyClassName="p-0">
            <QueryState query={actions}>
              {(d) => (
                <ol className="divide-y divide-border">
                  {d.items.map((ac) => (
                    <li key={ac.seq} className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="tabular text-subtle">step {ac.step}</span>
                        <Badge>{ac.kind === "tool_call" ? "tool call" : ac.kind}</Badge>
                        {ac.tool && <span className="font-mono">{ac.tool}</span>}
                        <StatusBadge status={ac.status} label={ac.status === "invalid" ? "Rejected by validation" : undefined} />
                        {ac.error_code && <span className="text-danger">{ac.error_code}</span>}
                        <span className="ml-auto text-subtle">{formatDuration(ac.duration_ms)}</span>
                      </div>
                      {(ac.input || ac.result) && (
                        <details className="mt-2">
                          <summary className="cursor-pointer text-xs text-accent">Input and result</summary>
                          <div className="mt-2 grid gap-2 md:grid-cols-2">
                            {ac.input && <JsonView value={ac.input} label="Tool input" />}
                            {ac.result && <JsonView value={ac.result} label="Tool result" />}
                          </div>
                        </details>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </QueryState>
          </Panel>
          <ConfirmDialog
            open={deciding !== null}
            onClose={() => setDeciding(null)}
            title={deciding?.decision === "approved" ? "Approve this tool operation" : "Reject this tool operation"}
            confirmLabel={deciding?.decision === "approved" ? "Approve operation" : "Reject operation"}
            tone={deciding?.decision === "approved" ? "primary" : "danger"}
            canConfirm={confirmed}
            onConfirm={async () => {
              if (!deciding) return;
              await agents.decide(projectId, deciding.approval.id, { decision: deciding.decision, operation_sha256: deciding.approval.operation_sha256 });
              await client.invalidateQueries({ queryKey: ["agent-approvals", projectId, executionId] });
              await client.invalidateQueries({ queryKey: ["agent-execution", projectId, executionId] });
            }}
          >
            {deciding && <JsonView value={deciding.approval} label="Operation awaiting approval" />}
            <Checkbox label="I reviewed the exact operation (hash above) this decision applies to." checked={confirmed} onChange={(ev) => setConfirmed(ev.target.checked)} />
          </ConfirmDialog>
        </div>
      )}
    </QueryState>
  );
}
