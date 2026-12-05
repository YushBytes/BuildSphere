"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileDown, Wrench } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { JsonView } from "@/components/ui/code";
import { DataTable, Pager, TabPanel, Tabs } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Select, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { quality } from "@/lib/api/endpoints";
import type { QualityFinding } from "@/lib/api/types";
import { formatDateTime, formatDuration, humanize } from "@/lib/format";
import { GATE_EXPLANATION } from "@/lib/status";

export default function QualityRunPage() {
  const { projectId, runId } = useParams<{ projectId: string; runId: string }>();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const run = useQuery({
    queryKey: ["quality-run", projectId, runId],
    queryFn: ({ signal }) => quality.run(projectId, runId, signal),
    refetchInterval: (q) => (q.state.data && ["queued", "running", "awaiting_approval"].includes(q.state.data.status) ? 3000 : false),
  });
  const [tab, setTab] = useState("gate");
  const [planDecision, setPlanDecision] = useState<"approved" | "rejected" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const gate = useQuery({ queryKey: ["quality-gate", projectId, runId], queryFn: ({ signal }) => quality.gate(projectId, runId, signal), enabled: run.data?.status === "completed" });
  const checks = useQuery({ queryKey: ["quality-checks", projectId, runId], queryFn: ({ signal }) => quality.checks(projectId, runId, signal), enabled: Boolean(run.data) });
  const plan = useQuery({ queryKey: ["quality-plan", projectId, runId], queryFn: ({ signal }) => quality.plan(projectId, runId, signal), enabled: Boolean(run.data) });

  return (
    <QueryState query={run}>
      {(r) => (
        <div className="space-y-4">
          <PageHeader
            title="Quality run"
            status={<>{r.gate_outcome ? <StatusBadge status={r.gate_outcome} /> : null}<StatusBadge status={r.status} /></>}
            description={`Profile ${r.profile.id}@${r.profile.version} · revision ${r.revision_sha256.slice(0, 12)} · ${formatDateTime(r.created_at)}`}
            actions={
              <>
                <a className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface-2 px-3 text-[13px] hover:bg-surface-3" href={quality.reportUrl(projectId, runId, "markdown")}><FileDown className="size-3.5" aria-hidden /> Markdown report</a>
                <a className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface-2 px-3 text-[13px] hover:bg-surface-3" href={quality.reportUrl(projectId, runId, "json")}>JSON</a>
                {r.status === "completed" && r.gate_outcome && r.gate_outcome !== "PASS" && (
                  <Link href={`/projects/${projectId}/recovery?quality_run=${r.id}`} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface-2 px-3 text-[13px] hover:bg-surface-3"><Wrench className="size-3.5" aria-hidden /> Recovery cases</Link>
                )}
              </>
            }
          />
          {r.status === "awaiting_approval" && plan.data && (
            <Notice tone="warning" title="The verification plan needs an approval before execution checks run">
              Reasons: {plan.data.approval_reasons.join(", ") || "—"}. Approval binds to plan hash <span className="font-mono">{plan.data.plan_sha256.slice(0, 16)}…</span>.
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="primary" disabled={!isAdmin} onClick={() => { setConfirmed(false); setPlanDecision("approved"); }}>Review and approve plan</Button>
                <Button size="sm" disabled={!isAdmin} onClick={() => { setConfirmed(false); setPlanDecision("rejected"); }}>Reject</Button>
                {!isAdmin && <span className="text-xs text-muted">Owners and admins approve plans.</span>}
              </div>
            </Notice>
          )}
          {r.failure_code && <Notice tone="danger" title={r.failure_code}>{r.failure_message}</Notice>}
          <Tabs label="Quality run sections" value={tab} onChange={setTab} tabs={[
            { id: "gate", label: "Gate" },
            { id: "checks", label: "Checks", count: checks.data?.items.length },
            { id: "findings", label: "Findings" },
            { id: "plan", label: "Plan" },
            { id: "input", label: "Input and environment" },
          ]} />
          <TabPanel id={tab}>
            {tab === "gate" && (
              r.status !== "completed" ? <EmptyState title="The gate is decided when the run completes" /> : (
                <QueryState query={gate}>
                  {(g) => (
                    <div className="space-y-3">
                      {g.current && (
                        <Panel title="Current decision" actions={<StatusBadge status={g.current.outcome} />}>
                          <p className="text-[13px]">{GATE_EXPLANATION[g.current.outcome]}</p>
                          <p className="mt-1 text-xs text-muted">Policy {g.current.policy_version} · {humanize(g.current.trigger)} · {formatDateTime(g.current.created_at)}</p>
                          <div className="mt-3"><JsonView value={g.current.decision} label="Gate decision detail" /></div>
                        </Panel>
                      )}
                      {g.history.length > 1 && (
                        <Panel title="Decision history" bodyClassName="p-0">
                          <DataTable caption="Gate decisions" rows={g.history} rowKey={(h) => h.id}
                            columns={[
                              { key: "o", header: "Outcome", cell: (h) => <StatusBadge status={h.outcome} /> },
                              { key: "t", header: "Trigger", cell: (h) => humanize(h.trigger) },
                              { key: "w", header: "When", cell: (h) => formatDateTime(h.created_at) },
                            ]} />
                        </Panel>
                      )}
                    </div>
                  )}
                </QueryState>
              )
            )}
            {tab === "checks" && (
              <QueryState query={checks} isEmpty={(d) => d.items.length === 0}>
                {(d) => (
                  <DataTable caption="Checks" rows={d.items} rowKey={(c) => c.id}
                    columns={[
                      { key: "id", header: "Check", cell: (c) => <span className="font-mono text-xs">{c.check_id}</span> },
                      { key: "fam", header: "Family", cell: (c) => humanize(c.family), hideBelow: "md" },
                      { key: "req", header: "Required", cell: (c) => (c.required ? <Badge tone="accent">required</Badge> : <Badge>optional</Badge>) },
                      { key: "status", header: "Result", cell: (c) => <StatusBadge status={c.status} /> },
                      { key: "summary", header: "Summary", cell: (c) => <span className="text-xs text-muted">{c.summary ?? c.reason_code ?? ""}</span>, hideBelow: "sm" },
                      { key: "dur", header: "Duration", cell: (c) => <span className="tabular text-xs">{formatDuration(c.duration_ms)}</span>, hideBelow: "lg" },
                    ]} />
                )}
              </QueryState>
            )}
            {tab === "findings" && <FindingsTab projectId={projectId} runId={runId} isAdmin={isAdmin} />}
            {tab === "plan" && (
              <QueryState query={plan}>
                {(p) => (
                  <div className="space-y-3">
                    <KeyValue columns={3} items={[["Plan hash", <Hash key="h" value={p.plan_sha256} label="plan hash" />], ["Requires approval", p.requires_approval ? "yes" : "no"], ["Approved", p.approved ? "yes" : "no"]]} />
                    <DataTable caption="Planned sandbox executions" rows={p.executions} rowKey={(x) => x.check_id}
                      columns={[
                        { key: "c", header: "Check", cell: (x) => <span className="font-mono text-xs">{x.check_id}</span> },
                        { key: "p", header: "Purpose", cell: (x) => x.purpose },
                        { key: "n", header: "Network", cell: (x) => <Badge tone={x.network === "none" ? "success" : "warning"}>{x.network}</Badge> },
                        { key: "h", header: "Command hash", cell: (x) => <Hash value={x.command_sha256} label="command hash" />, hideBelow: "md" },
                      ]} />
                  </div>
                )}
              </QueryState>
            )}
            {tab === "input" && (
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Verified input"><JsonView value={r.input} label="Input identity" /></Panel>
                <Panel title="Environment"><JsonView value={(r as unknown as Record<string, unknown>).environment ?? {}} label="Environment" /></Panel>
              </div>
            )}
          </TabPanel>
          <ConfirmDialog
            open={planDecision !== null}
            onClose={() => setPlanDecision(null)}
            title={planDecision === "approved" ? "Approve the verification plan" : "Reject the verification plan"}
            confirmLabel={planDecision === "approved" ? "Approve plan" : "Reject plan"}
            tone={planDecision === "approved" ? "primary" : "danger"}
            canConfirm={confirmed}
            onConfirm={async () => {
              if (!plan.data || !planDecision) return;
              await quality.decidePlan(projectId, runId, { decision: planDecision, plan_sha256: plan.data.plan_sha256 });
              await client.invalidateQueries({ queryKey: ["quality-run", projectId, runId] });
              await client.invalidateQueries({ queryKey: ["quality-plan", projectId, runId] });
            }}
          >
            {plan.data && (
              <>
                <p>The plan runs these checks as sandbox jobs (network none):</p>
                <ul className="list-inside list-disc text-xs text-muted">{plan.data.executions.map((x) => <li key={x.check_id}>{x.check_id} ({x.purpose}) in {x.image}</li>)}</ul>
                <p className="text-xs">Exact plan hash: <span className="font-mono break-all">{plan.data.plan_sha256}</span></p>
              </>
            )}
            <Checkbox label="I reviewed the planned executions this decision applies to." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          </ConfirmDialog>
        </div>
      )}
    </QueryState>
  );
}

function FindingsTab({ projectId, runId, isAdmin }: { projectId: string; runId: string; isAdmin: boolean }) {
  const client = useQueryClient();
  const [severity, setSeverity] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<QualityFinding | null>(null);
  const [waive, setWaive] = useState<QualityFinding | null>(null);
  const [reason, setReason] = useState("");
  const [status, setStatus] = useState<"accepted_risk" | "suppressed">("accepted_risk");
  const findings = useQuery({ queryKey: ["quality-findings", projectId, runId, severity, offset], queryFn: ({ signal }) => quality.findings(projectId, runId, { severity: severity || undefined, limit: 50, offset }, signal) });
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-xs text-muted">Severity
        <Select value={severity} onChange={(e) => { setOffset(0); setSeverity(e.target.value); }} className="w-36">
          <option value="">All</option>
          {["critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
      </label>
      <QueryState query={findings} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No findings" description="No finding matched (or the run produced none)." />}>
        {(d) => (
          <>
            <DataTable caption="Findings" rows={d.items} rowKey={(f) => f.id}
              columns={[
                { key: "t", header: "Finding", cell: (f) => <button type="button" className="text-left hover:text-accent" onClick={() => setSelected(f)}>{f.title}</button> },
                { key: "s", header: "Severity", cell: (f) => <StatusBadge status={f.severity} label={f.severity} /> },
                { key: "c", header: "Check", cell: (f) => <span className="font-mono text-xs">{f.check_id}</span>, hideBelow: "sm" },
                { key: "l", header: "Location", cell: (f) => <span className="font-mono text-xs">{f.path ?? "—"}{f.line_start ? `:${f.line_start}` : ""}</span>, hideBelow: "md" },
                { key: "st", header: "State", cell: (f) => <StatusBadge status={String(f.state ?? f.status ?? "open")} /> },
              ]} />
            <Pager label="Findings" total={d.total} limit={d.limit} offset={d.offset} onChange={setOffset} />
          </>
        )}
      </QueryState>
      {selected && (
        <Panel title={selected.title} actions={<><Button size="sm" disabled={!isAdmin} onClick={() => { setReason(""); setWaive(selected); }}>Waive…</Button><Button size="sm" variant="ghost" onClick={() => setSelected(null)}>Close</Button></>}>
          <KeyValue columns={3} items={[["Rule", selected.rule], ["Fingerprint", <Hash key="f" value={selected.fingerprint} label="fingerprint" />], ["Location", `${selected.path ?? "—"}${selected.line_start ? `:${selected.line_start}` : ""}`]]} />
          <div className="mt-3"><JsonView value={selected} label="Finding evidence" /></div>
          {!isAdmin && <p className="mt-2 text-xs text-muted">Waivers need an owner or admin; they are audited and never change a completed gate decision by themselves.</p>}
        </Panel>
      )}
      <ConfirmDialog
        open={waive !== null}
        onClose={() => setWaive(null)}
        title="Waive this finding"
        confirmLabel="Record waiver"
        canConfirm={reason.trim().length >= 10}
        onConfirm={async () => {
          if (!waive) return;
          await quality.suppress(projectId, waive.fingerprint, { status, reason: reason.trim() });
          await client.invalidateQueries({ queryKey: ["quality-findings", projectId, runId] });
        }}
      >
        <p>A waiver is recorded against the finding fingerprint with your identity and reason, and is audited. The current gate decision is not changed by this interface; Quality Guardian applies waivers on its next evaluation.</p>
        <Field label="Type">{(p) => (
          <Select {...p} value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
            <option value="accepted_risk">Accepted risk</option>
            <option value="suppressed">Suppressed (false positive)</option>
          </Select>
        )}</Field>
        <Field label="Reason" required hint="At least 10 characters.">{(p) => <Textarea {...p} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
      </ConfirmDialog>
    </div>
  );
}
