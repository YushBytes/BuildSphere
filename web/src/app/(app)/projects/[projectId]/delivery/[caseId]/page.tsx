"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileDown, PackagePlus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ProviderBadge } from "@/components/delivery/capabilities";
import { useRole } from "@/components/providers";
import { DiffView } from "@/components/ui/code";
import { DataTable, TabPanel, Tabs } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { request } from "@/lib/api/client";
import { delivery } from "@/lib/api/endpoints";
import { blockingReasons } from "@/lib/delivery";
import { formatDateTime, humanize } from "@/lib/format";

const ACTIVE = ["CREATED", "VALIDATING", "APPROVED", "PREPARING", "REPOSITORY_UPDATED", "COMMITTED", "RELEASE_PREPARED", "BUILDING", "DEPLOYING", "DEPLOYED", "VERIFYING", "ROLLING_BACK"];

export default function DeliveryCasePage() {
  const { projectId, caseId } = useParams<{ projectId: string; caseId: string }>();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const dc = useQuery({
    queryKey: ["delivery-case", projectId, caseId],
    queryFn: ({ signal }) => delivery.case(projectId, caseId, signal),
    refetchInterval: (q) => (q.state.data && ACTIVE.includes(q.state.data.state) ? 3000 : false),
  });
  const changeset = useQuery({ queryKey: ["delivery-changeset", projectId, caseId, dc.data?.changeset_sha256], queryFn: ({ signal }) => delivery.changeset(projectId, caseId, signal), enabled: Boolean(dc.data?.changeset_sha256), retry: false });
  const events = useQuery({ queryKey: ["delivery-events", projectId, caseId, dc.data?.state_version], queryFn: ({ signal }) => delivery.events(projectId, caseId, signal) });
  const report = useQuery({ queryKey: ["delivery-report", projectId, caseId, dc.data?.state], queryFn: ({ signal }) => delivery.report(projectId, caseId, signal) });
  const [tab, setTab] = useState("changeset");
  const [dialog, setDialog] = useState<"approved" | "rejected" | "release" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [note, setNote] = useState("");
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: ["delivery-case", projectId, caseId] });
    await client.invalidateQueries({ queryKey: ["delivery-cases", projectId] });
  };

  return (
    <QueryState query={dc}>
      {(c) => {
        const reasons = blockingReasons(c);
        const waiting = c.state === "AWAITING_APPROVAL" && c.stage === "repository";
        const cs = changeset.data;
        return (
          <div className="space-y-4">
            <PageHeader
              title={<span className="font-mono">{c.branch}</span>}
              status={<><StatusBadge status={c.state} /><Badge>{c.stage} stage</Badge></>}
              description={`Delivery case ${c.id} · ${formatDateTime(c.created_at)}`}
              actions={
                <>
                  <a href={delivery.reportUrl(projectId, caseId)} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface-2 px-3 text-[13px] hover:bg-surface-3"><FileDown className="size-3.5" aria-hidden /> Report</a>
                  {c.state === "PUSHED" && <Button variant="primary" disabled={!isAdmin} onClick={() => { setConfirmed(false); setDialog("release"); }}><PackagePlus className="size-3.5" aria-hidden /> Create release</Button>}
                </>
              }
            />
            {reasons.length > 0 && (
              <Notice tone={c.state === "NEEDS_HUMAN_REVIEW" ? "warning" : "danger"} title={c.state === "REJECTED" ? "Why this delivery is blocked" : c.state === "NEEDS_HUMAN_REVIEW" ? "Why this delivery needs a person" : "What went wrong"}>
                <ul className="list-inside list-disc">{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
              </Notice>
            )}
            {(c.waiver as { used?: boolean; reason?: string; gate_outcome?: string }).used && (
              <Notice tone="warning" title={`Delivered under a quality-gate waiver (gate ${(c.waiver as { gate_outcome?: string }).gate_outcome})`}>{String((c.waiver as { reason?: string }).reason ?? "")}</Notice>
            )}
            {waiting && cs && (
              <Notice tone="warning" title="The change set is waiting for an owner/admin decision">
                Approval binds to change-set hash <span className="font-mono">{cs.changeset_sha256.slice(0, 16)}…</span> covering the repository, branch, target head, every file and the commit message. Before writing, the target head is re-checked.
                <div className="mt-2 flex gap-2">
                  <Button size="sm" variant="primary" disabled={!isAdmin || !cs.verified} onClick={() => { setConfirmed(false); setDialog("approved"); }}>Review and approve</Button>
                  <Button size="sm" disabled={!isAdmin} onClick={() => { setConfirmed(false); setDialog("rejected"); }}>Reject</Button>
                </div>
              </Notice>
            )}
            <div className="grid gap-4 lg:grid-cols-3">
              <Panel title="Evidence">
                <KeyValue columns={1} items={[
                  ["Quality run", <Link key="q" href={`/projects/${projectId}/quality/${c.quality_run_id}`} className="font-mono text-xs text-accent">{c.quality_run_id.slice(0, 8)}</Link>],
                  ["Gate decision", <Hash key="g" value={c.gate_decision_id} length={8} label="gate decision" />],
                  ["Recovery case", c.recovery_case_id ? <Link key="r" href={`/projects/${projectId}/recovery/${c.recovery_case_id}`} className="font-mono text-xs text-accent">{c.recovery_case_id.slice(0, 8)}</Link> : "—"],
                  ["Verified revision", <Hash key="v" value={c.revision_sha256} label="revision" />],
                  ["Policy", c.policy_version],
                ]} />
              </Panel>
              <Panel title="Eligibility" description="Deterministic checks; no agent participates" className="lg:col-span-2">
                {(c.eligibility.checks ?? []).length === 0 ? <p className="text-xs text-muted">Not evaluated yet.</p> : (
                  <ul className="grid gap-1.5 sm:grid-cols-2">
                    {(c.eligibility.checks ?? []).map((ch) => (
                      <li key={ch.check} className="flex items-start gap-2 text-xs">
                        <StatusBadge status={ch.ok ? "passed" : "failed"} label={ch.ok ? "OK" : "No"} />
                        <span><span className="text-fg">{humanize(ch.check)}</span> <span className="text-muted">{ch.detail}</span></span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </div>
            <Panel title="Repository" description="Dedicated branch, fast-forward only, never force-pushed">
              <KeyValue columns={3} items={[
                ["Branch", <span key="b" className="font-mono text-xs">{c.branch} ({c.branch_mode})</span>],
                ["Base head", <Hash key="h" value={c.base_head_sha} label="base head" />],
                ["Change set", <Hash key="cs" value={c.changeset_sha256} label="change-set hash" />],
                ["Commit", c.commit_sha ? <Hash key="c" value={c.commit_sha} label="commit" /> : "not committed"],
                ["Pushed", c.pushed_at ? formatDateTime(c.pushed_at) : "not pushed"],
                ["Summary", c.changeset_summary ? Object.entries(c.changeset_summary).filter(([, v]) => v).map(([k, v]) => `${v} ${k}`).join(" · ") || "—" : "—"],
              ]} />
            </Panel>
            <Tabs label="Delivery sections" value={tab} onChange={setTab} tabs={[
              { id: "changeset", label: "Change set" },
              { id: "releases", label: "Releases", count: c.releases?.length },
              { id: "deployments", label: "Deployments", count: c.deployments?.length },
              { id: "approvals", label: "Approvals", count: c.approvals?.length },
              { id: "history", label: "History" },
              { id: "report", label: "Report" },
            ]} />
            <TabPanel id={tab}>
              {tab === "changeset" && (!c.changeset_sha256 ? <EmptyState title="No change set computed" /> : (
                <QueryState query={changeset}>
                  {(s) => (
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <ProviderBadge provider={s.provider} /><span className="font-mono">{s.repository}</span><span className="text-muted">{s.base_branch} → {s.branch}</span>
                        {s.verified ? <Badge tone="success">hash recomputed and valid</Badge> : <Badge tone="danger">hash mismatch</Badge>}
                      </div>
                      {s.conflicts.length > 0 && <Notice tone="warning" title="Conflicts: the target changed since the snapshot (nothing was overwritten)">{s.conflicts.map((x) => `${x.path}: ${x.reason}`).join(" · ")}</Notice>}
                      {s.problems.length > 0 && <Notice tone="danger" title="Problems">{s.problems.map((x) => `${x.path || "change set"}: ${x.message}`).join(" · ")}</Notice>}
                      <DataTable caption="Changed files" rows={s.files} rowKey={(f) => f.path}
                        columns={[
                          { key: "p", header: "Path", cell: (f) => <span className="font-mono text-xs">{f.path}</span> },
                          { key: "o", header: "Operation", cell: (f) => <Badge tone={f.op === "delete" ? "danger" : f.op === "create" ? "success" : "info"}>{f.op}</Badge> },
                          { key: "s", header: "Status", cell: (f) => <StatusBadge status={f.status === "pending" ? "pending" : "succeeded"} label={humanize(f.status)} /> },
                          { key: "g", header: "Git blob", cell: (f) => <Hash value={f.new_git_sha} label="git blob id" />, hideBelow: "md" },
                        ]} />
                      <details open><summary className="cursor-pointer text-xs text-accent">Commit message</summary><pre className="mt-1 whitespace-pre-wrap rounded border border-border bg-code p-2 font-mono text-xs">{s.commit_message}</pre></details>
                      {Object.entries(s.diffs ?? {}).map(([path, diff]) => <DiffView key={path} path={path} diff={diff} />)}
                    </div>
                  )}
                </QueryState>
              ))}
              {tab === "releases" && (
                (c.releases ?? []).length === 0 ? <EmptyState title="No releases" description="A release is created from a pushed delivery." /> : (
                  <DataTable caption="Releases" rows={c.releases ?? []} rowKey={(r) => r.id} rowHref={(r) => `/projects/${projectId}/releases?release=${r.id}`}
                    columns={[
                      { key: "v", header: "Version", cell: (r) => <span className="font-mono text-xs">{r.version}</span> },
                      { key: "s", header: "State", cell: (r) => <StatusBadge status={r.state} /> },
                      { key: "a", header: "Artifact", cell: (r) => <Hash value={r.artifact_sha256} label="artifact hash" /> },
                    ]} />
                )
              )}
              {tab === "deployments" && (
                (c.deployments ?? []).length === 0 ? <EmptyState title="No deployments" /> : (
                  <DataTable caption="Deployments" rows={c.deployments ?? []} rowKey={(d) => d.id} rowHref={(d) => `/projects/${projectId}/deployments?deployment=${d.id}`}
                    columns={[
                      { key: "k", header: "Kind", cell: (d) => <Badge>{d.kind}</Badge> },
                      { key: "s", header: "State", cell: (d) => <StatusBadge status={d.state} /> },
                    ]} />
                )
              )}
              {tab === "approvals" && (
                (c.approvals ?? []).length === 0 ? <EmptyState title="No decisions recorded" /> : (
                  <DataTable caption="Approvals" rows={c.approvals ?? []} rowKey={(a) => a.id}
                    columns={[
                      { key: "st", header: "Stage", cell: (a) => <Badge>{a.stage}</Badge> },
                      { key: "d", header: "Decision", cell: (a) => <StatusBadge status={a.invalidated_at ? "stale" : a.decision} label={a.invalidated_at ? `${a.decision} (invalidated)` : undefined} /> },
                      { key: "h", header: "Bound to", cell: (a) => <Hash value={a.subject_sha256} label="subject hash" /> },
                      { key: "by", header: "Decided by", cell: (a) => <Hash value={a.decided_by} length={8} label="user id" />, hideBelow: "sm" },
                      { key: "w", header: "When", cell: (a) => <span className="text-xs">{formatDateTime(a.created_at)}{a.invalidation_reason ? ` · ${a.invalidation_reason}` : ""}</span>, hideBelow: "md" },
                    ]} />
                )
              )}
              {tab === "history" && (
                <QueryState query={events}>
                  {(e) => (
                    <ol className="space-y-1">
                      {e.items.map((h) => (
                        <li key={h.seq} className="flex flex-wrap items-baseline gap-2 text-xs">
                          <span className="tabular text-subtle">{h.seq}.</span>
                          <span className="font-mono">{h.from ?? "∅"} → {h.to}</span>
                          <span className="text-muted">{h.reason}</span>
                          <span className="text-subtle">({h.actor}, {formatDateTime(h.at)})</span>
                        </li>
                      ))}
                    </ol>
                  )}
                </QueryState>
              )}
              {tab === "report" && (
                <QueryState query={report}>
                  {(r) => (
                    <div className="space-y-3">
                      {r.integrations.map((i) => <Notice key={i} tone="warning">{i}</Notice>)}
                      <Panel title="Limitations"><ul className="list-inside list-disc text-xs text-muted">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul></Panel>
                      <p className="text-xs text-muted">The full chain (source → quality → recovery → approvals → commit → artifact → deployment → health) is in the downloadable report.</p>
                    </div>
                  )}
                </QueryState>
              )}
            </TabPanel>
            <ConfirmDialog
              open={dialog !== null}
              onClose={() => setDialog(null)}
              title={dialog === "release" ? "Create a release" : dialog === "approved" ? "Approve the change set" : "Reject the change set"}
              confirmLabel={dialog === "release" ? "Create release" : dialog === "approved" ? "Approve change set" : "Reject change set"}
              tone={dialog === "rejected" ? "danger" : "primary"}
              canConfirm={dialog === "rejected" || confirmed}
              onConfirm={async () => {
                if (dialog === "release") {
                  await request(`v1/projects/${projectId}/delivery/cases/${caseId}/releases`, { method: "POST", body: {} });
                } else if (cs && dialog) {
                  await delivery.approveChangeset(projectId, caseId, { decision: dialog, changeset_sha256: cs.changeset_sha256, note: note.trim() || undefined });
                }
                await refresh();
              }}
            >
              {dialog === "release" ? (
                <>
                  <p>Builds a release from commit <span className="font-mono">{c.commit_sha?.slice(0, 12)}</span> in the Assembly Sandbox (Python source archive, network none). The artifact is accepted only after its hash and every file are re-verified against the revision.</p>
                  <Checkbox label="Create the release." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                </>
              ) : cs ? (
                <>
                  <KeyValue columns={2} items={[
                    ["Repository", `${cs.repository} (${cs.provider})`],
                    ["Branch", `${cs.base_branch} → ${cs.branch} (${cs.branch_mode})`],
                    ["Target head", <Hash key="t" value={cs.target_head_sha} label="target head" />],
                    ["Files", cs.files.filter((f) => f.status === "pending").map((f) => `${f.op} ${f.path}`).join(", ")],
                  ]} />
                  {cs.provider === "fake" && <Notice tone="warning">This repository uses the FAKE provider: the commit goes to a deterministic test repository, not GitHub.</Notice>}
                  {Object.entries(cs.diffs ?? {}).map(([path, diff]) => <DiffView key={path} path={path} diff={diff} />)}
                  <p className="text-xs">Exact change-set hash: <span className="font-mono break-all">{cs.changeset_sha256}</span></p>
                  <Field label="Note (optional)">{(p) => <Textarea {...p} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
                  {dialog === "approved" && <Checkbox label="I reviewed every change. Nothing will be force-pushed; if the target moves, this approval is invalidated." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />}
                </>
              ) : null}
            </ConfirmDialog>
          </div>
        );
      }}
    </QueryState>
  );
}
