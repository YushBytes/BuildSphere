"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { DiffView, JsonView } from "@/components/ui/code";
import { DataTable, TabPanel, Tabs } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { recovery } from "@/lib/api/endpoints";
import type { Json, RecoveryProposal } from "@/lib/api/types";
import { formatDateTime, humanize } from "@/lib/format";

const OUTCOME_COPY: Record<string, string> = {
  VERIFIED: "Targets resolved, no new blocking findings or regressions, and the gate passed on exactly the repaired revision.",
  PARTIALLY_VERIFIED: "Some targets were resolved, but not everything required for VERIFIED holds. This is not a successful repair.",
  FAILED_VERIFICATION: "Verification ran and the repair did not hold.",
  INCOMPLETE_VERIFICATION: "Required evidence was missing; missing evidence is never a pass.",
  NEEDS_HUMAN_REVIEW: "The engine stopped and needs a person.",
};

export default function RecoveryCasePage() {
  const { projectId, caseId } = useParams<{ projectId: string; caseId: string }>();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const active = ["CREATED", "ANALYZING", "DIAGNOSED", "APPROVED", "APPLYING", "APPLIED", "VERIFYING"];
  const rc = useQuery({
    queryKey: ["recovery-case", projectId, caseId],
    queryFn: ({ signal }) => recovery.case(projectId, caseId, signal),
    refetchInterval: (q) => (q.state.data && active.includes(q.state.data.state) ? 3000 : false),
  });
  const proposal = useQuery({
    queryKey: ["recovery-proposal", projectId, caseId, rc.data?.current_proposal_id],
    queryFn: ({ signal }) => recovery.proposal(projectId, caseId, rc.data?.current_proposal_id as string, signal),
    enabled: Boolean(rc.data?.current_proposal_id),
  });
  const hasAttempt = Boolean(rc.data?.attempts?.length);
  const verification = useQuery({ queryKey: ["recovery-verification", projectId, caseId], queryFn: ({ signal }) => recovery.verification(projectId, caseId, signal), enabled: hasAttempt, retry: false });
  const comparison = useQuery({ queryKey: ["recovery-comparison", projectId, caseId], queryFn: ({ signal }) => recovery.comparison(projectId, caseId, signal), enabled: hasAttempt, retry: false });
  const events = useQuery({ queryKey: ["recovery-events", projectId, caseId], queryFn: ({ signal }) => recovery.events(projectId, caseId, signal) });
  const [tab, setTab] = useState("diagnosis");
  const [dialog, setDialog] = useState<"approve" | "reject" | "start" | "rollback" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [ackHigh, setAckHigh] = useState(false);
  const [text, setText] = useState("");
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: ["recovery-case", projectId, caseId] });
    await client.invalidateQueries({ queryKey: ["recovery-proposal", projectId, caseId] });
    await client.invalidateQueries({ queryKey: ["recovery-events", projectId, caseId] });
  };
  const open = (d: typeof dialog) => {
    setConfirmed(false);
    setAckHigh(false);
    setText("");
    setDialog(d);
  };

  return (
    <QueryState query={rc}>
      {(c) => {
        const p = proposal.data;
        const diag = c.diagnosis as Json & { observations?: Json[]; hypotheses?: Json[]; inferences?: Json[]; unknowns?: unknown[]; probable_root_cause?: Json; repairability?: string; recommended_action?: string };
        return (
          <div className="space-y-4">
            <PageHeader
              title={c.description}
              status={<><StatusBadge status={c.state} />{c.outcome && <StatusBadge status={c.outcome} />}</>}
              description={`${humanize(c.category)} · ${c.severity} severity · opened ${formatDateTime(c.created_at)}`}
              actions={
                <>
                  {c.state === "APPROVED" && <Button variant="primary" disabled={!isAdmin} onClick={() => open("start")}><Play className="size-3.5" aria-hidden /> Apply in sandbox</Button>}
                  {hasAttempt && ["VERIFIED", "FAILED", "NEEDS_HUMAN_REVIEW"].includes(c.state) && <Button variant="danger" disabled={!isAdmin} onClick={() => open("rollback")}><RotateCcw className="size-3.5" aria-hidden /> Roll back</Button>}
                </>
              }
            />
            {c.outcome && OUTCOME_COPY[c.outcome] && <Notice tone={c.outcome === "VERIFIED" ? "success" : c.outcome === "PARTIALLY_VERIFIED" ? "warning" : "danger"} title={humanize(c.outcome)}>{OUTCOME_COPY[c.outcome]}</Notice>}
            {c.failure_code && <Notice tone="danger" title={c.failure_code}>{c.failure_message}</Notice>}
            {["PROPOSAL_READY", "AWAITING_APPROVAL"].includes(c.state) && p && (
              <Notice tone="warning" title="A repair proposal is waiting for your decision">
                Risk <strong>{p.risk}</strong>. Approval binds to proposal hash <span className="font-mono">{p.proposal_sha256.slice(0, 16)}…</span>.
                <div className="mt-2 flex gap-2">
                  <Button size="sm" variant="primary" disabled={!isAdmin || p.risk === "PROHIBITED"} onClick={() => open("approve")}>Review and approve</Button>
                  <Button size="sm" disabled={!isAdmin} onClick={() => open("reject")}>Reject</Button>
                  {!isAdmin && <span className="text-xs text-muted">Owners and admins decide repairs.</span>}
                </div>
              </Notice>
            )}
            <div className="grid gap-4 lg:grid-cols-3">
              <Panel title="Baseline">
                <KeyValue columns={1} items={[
                  ["Base revision", <Hash key="b" value={c.base_revision_sha256} label="base revision" />],
                  ["Current revision", <Hash key="c" value={c.current_revision_sha256} label="current revision" />],
                  ["Quality run", c.quality_run_id ? <Link key="q" href={`/projects/${projectId}/quality/${c.quality_run_id}`} className="font-mono text-xs text-accent">{c.quality_run_id.slice(0, 8)}</Link> : "—"],
                  ["Classification", `${humanize(String((c.classification as Json).category ?? c.category))} (${String((c.classification as Json).basis ?? "")})`],
                ]} />
              </Panel>
              <Panel title="Attempts" className="lg:col-span-2" bodyClassName="p-0">
                {hasAttempt ? (
                  <DataTable caption="Repair attempts" rows={(c.attempts ?? []) as Json[]} rowKey={(a) => String(a.id)}
                    columns={[
                      { key: "s", header: "Status", cell: (a) => <StatusBadge status={String(a.status)} /> },
                      { key: "o", header: "Outcome", cell: (a) => (a.outcome ? <StatusBadge status={String(a.outcome)} /> : "—") },
                      { key: "r", header: "Repaired revision", cell: (a) => <Hash value={a.repaired_revision_sha256 as string | null} label="repaired revision" /> },
                      { key: "v", header: "Verification run", cell: (a) => (a.verification_quality_run_id ? <Link className="font-mono text-xs text-accent" href={`/projects/${projectId}/quality/${String(a.verification_quality_run_id)}`}>{String(a.verification_quality_run_id).slice(0, 8)}</Link> : "—"), hideBelow: "sm" },
                    ]} />
                ) : <EmptyState title="No repair attempted yet" />}
              </Panel>
            </div>
            <Tabs label="Recovery sections" value={tab} onChange={setTab} tabs={[
              { id: "diagnosis", label: "Diagnosis" },
              { id: "proposal", label: "Proposal" },
              { id: "verification", label: "Verification" },
              { id: "history", label: "History" },
            ]} />
            <TabPanel id={tab}>
              {tab === "diagnosis" && (
                <div className="grid gap-4 lg:grid-cols-2">
                  <Panel title="Verified observations" description="Tool results with evidence ids">
                    {(diag.observations ?? []).length === 0 ? <p className="text-xs text-muted">None.</p> : (
                      <ul className="space-y-2">{(diag.observations ?? []).map((o, i) => <li key={i} className="rounded border border-border bg-surface-2 p-2 text-xs"><Badge tone="success">{String(o.basis)}</Badge> <span className="text-fg">{String(o.statement)}</span></li>)}</ul>
                    )}
                  </Panel>
                  <Panel title="AI hypotheses" description="Model-generated; never confirmed facts">
                    {(diag.hypotheses ?? []).length === 0 ? <p className="text-xs text-muted">No hypotheses were needed{diag.probable_root_cause ? ": the root cause is stated by a tool result." : "."}</p> : (
                      <ul className="space-y-2">{(diag.hypotheses ?? []).map((h, i) => <li key={i} className="rounded border border-border bg-surface-2 p-2 text-xs"><Badge tone="warning">hypothesis · {String(h.confidence ?? "")}</Badge> <span className="text-fg">{String(h.statement)}</span></li>)}</ul>
                    )}
                  </Panel>
                  <Panel title="Probable root cause" className="lg:col-span-2">
                    {diag.probable_root_cause ? <p className="text-[13px]"><Badge tone={diag.probable_root_cause.basis === "tool_result" ? "success" : "warning"}>{String(diag.probable_root_cause.basis)}</Badge> {String(diag.probable_root_cause.statement)}</p> : <p className="text-xs text-muted">Undetermined.</p>}
                    <p className="mt-2 text-xs text-muted">Repairability: {humanize(diag.repairability)} · recommended: {humanize(diag.recommended_action)}{(diag.unknowns ?? []).length ? ` · unknowns: ${(diag.unknowns ?? []).length}` : ""}</p>
                  </Panel>
                </div>
              )}
              {tab === "proposal" && (!c.current_proposal_id ? <EmptyState title="No proposal" /> : <QueryState query={proposal}>{(pr) => <ProposalView proposal={pr} />}</QueryState>)}
              {tab === "verification" && (
                !hasAttempt ? <EmptyState title="Verification happens after an approved proposal is applied" /> : (
                  <div className="grid gap-4 lg:grid-cols-2">
                    <Panel title="Verification result"><QueryState query={verification}>{(v) => <JsonView value={v} label="Verification" />}</QueryState></Panel>
                    <Panel title="Comparison with the baseline"><QueryState query={comparison}>{(v) => <JsonView value={v} label="Comparison" />}</QueryState></Panel>
                  </div>
                )
              )}
              {tab === "history" && (
                <QueryState query={events}>
                  {(e) => (
                    <ol className="space-y-1">
                      {e.state_history.map((h) => (
                        <li key={h.seq} className="flex flex-wrap items-baseline gap-2 text-xs">
                          <span className="tabular text-subtle">{h.seq}.</span>
                          <span className="font-mono">{h.from_state ?? "∅"} → {h.to_state}</span>
                          <span className="text-muted">{h.reason}</span>
                          <span className="text-subtle">({h.actor}, {formatDateTime(h.created_at)})</span>
                        </li>
                      ))}
                    </ol>
                  )}
                </QueryState>
              )}
            </TabPanel>
            <ConfirmDialog
              open={dialog !== null}
              onClose={() => setDialog(null)}
              title={dialog === "approve" ? "Approve this repair" : dialog === "reject" ? "Reject this repair" : dialog === "start" ? "Apply the approved repair" : "Roll back the repair"}
              confirmLabel={dialog === "approve" ? "Approve proposal" : dialog === "reject" ? "Reject proposal" : dialog === "start" ? "Apply in sandbox" : "Roll back"}
              tone={dialog === "approve" || dialog === "start" ? "primary" : "danger"}
              canConfirm={dialog === "start" ? confirmed : dialog === "rollback" ? text.trim().length >= 5 : dialog === "reject" ? true : confirmed && (p?.risk !== "HIGH" || ackHigh)}
              onConfirm={async () => {
                if (dialog === "start") await recovery.start(projectId, caseId);
                else if (dialog === "rollback") await recovery.rollback(projectId, caseId, text.trim());
                else if (p) {
                  if (c.state === "PROPOSAL_READY") await recovery.requestApproval(projectId, caseId, p.id);
                  await recovery.decide(projectId, caseId, p.id, { decision: dialog === "approve" ? "approved" : "rejected", proposal_sha256: p.proposal_sha256, acknowledge_high_risk: ackHigh || undefined, note: text.trim() || undefined });
                }
                await refresh();
              }}
            >
              {(dialog === "approve" || dialog === "reject") && p && (
                <>
                  <KeyValue columns={2} items={[
                    ["Risk", <StatusBadge key="r" status={p.risk === "LOW" ? "low" : p.risk === "MEDIUM" ? "medium" : p.risk === "HIGH" ? "high" : "prohibited"} label={p.risk} />],
                    ["Generated by", p.generated_by],
                    ["Files", p.files.map((f) => `${f.op} ${f.path}`).join(", ")],
                    ["Expected revision", <Hash key="e" value={p.expected_revision_sha256} label="expected revision" />],
                  ]} />
                  {p.risk_reasons.length > 0 && <Notice tone="warning" title="Risk reasons">{p.risk_reasons.join(" · ")}</Notice>}
                  {Object.entries(p.diffs).map(([path, diff]) => <DiffView key={path} path={path} diff={diff} />)}
                  <p className="text-xs">Exact proposal hash: <span className="font-mono break-all">{p.proposal_sha256}</span></p>
                  <Field label="Note (optional)">{(f) => <Textarea {...f} rows={2} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
                  {dialog === "approve" && (
                    <>
                      {p.risk === "HIGH" && <Checkbox label="I acknowledge this is a HIGH-risk change." checked={ackHigh} onChange={(e) => setAckHigh(e.target.checked)} />}
                      <Checkbox label="I reviewed exactly what will change; it will be applied in the sandbox and verified by Quality Guardian." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                    </>
                  )}
                </>
              )}
              {dialog === "start" && (
                <>
                  <p>The approved patch is applied by BuildSphere&apos;s harness in the Assembly Sandbox to a private repair workspace, producing a new revision. Quality Guardian then verifies exactly that revision.</p>
                  <Checkbox label="Start the repair attempt." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                </>
              )}
              {dialog === "rollback" && (
                <>
                  <p>Restores the repair workspace to the base revision (hash-verified). Proposals, approvals, patches and reports are kept.</p>
                  <Field label="Reason" required hint="At least 5 characters.">{(f) => <Textarea {...f} rows={2} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
                </>
              )}
            </ConfirmDialog>
          </div>
        );
      }}
    </QueryState>
  );
}

function ProposalView({ proposal: p }: { proposal: RecoveryProposal }) {
  return (
    <div className="space-y-4">
      <Panel title={`Proposal r${p.revision}`} actions={<><StatusBadge status={p.status} /><StatusBadge status={p.risk === "LOW" ? "low" : p.risk === "MEDIUM" ? "medium" : "high"} label={`${p.risk} risk`} /></>}>
        <KeyValue columns={3} items={[
          ["Proposal hash", <Hash key="h" value={p.proposal_sha256} label="proposal hash" />],
          ["Hash valid", p.hash_valid ? <Badge key="v" tone="success">recomputed and valid</Badge> : <Badge key="v" tone="danger">INVALID</Badge>],
          ["Generated by", p.generated_by],
          ["Base revision", <Hash key="b" value={p.base_revision_sha256} label="base revision" />],
          ["Expected revision", <Hash key="e" value={p.expected_revision_sha256} label="expected revision" />],
          ["Approvals", p.approvals.length],
        ]} />
        {typeof (p.explanation as Json).summary === "string" && <p className="mt-3 text-[13px]">{String((p.explanation as Json).summary)}</p>}
      </Panel>
      <Panel title="Exact changes" description="Unified diff of every affected file">
        <div className="space-y-3">{Object.entries(p.diffs).map(([path, diff]) => <DiffView key={path} path={path} diff={diff} />)}</div>
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Sandbox application plan"><JsonView value={p.apply_plan} label="Application plan" /></Panel>
        <Panel title="Verification plan"><JsonView value={p.verification_plan} label="Verification plan" /></Panel>
      </div>
    </div>
  );
}
