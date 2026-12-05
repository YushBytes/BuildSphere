"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, Stethoscope } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useState } from "react";

import { CapabilityNotice, ProviderBadge, useDeliveryCapabilities } from "@/components/delivery/capabilities";
import { RegisterEnvironment } from "@/components/delivery/register-environment";
import { useRole } from "@/components/providers";
import { JsonView } from "@/components/ui/code";
import { DataTable } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Select, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { ApiError, request } from "@/lib/api/client";
import { delivery } from "@/lib/api/endpoints";
import type { Deployment, DeliveryEnvironment, HealthResult } from "@/lib/api/types";
import { formatDateTime, relativeTime } from "@/lib/format";

export default function DeploymentsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const caps = useDeliveryCapabilities(projectId);
  const envs = useQuery({ queryKey: ["environments", projectId], queryFn: ({ signal }) => delivery.environments(projectId, signal) });
  const targets = useQuery({ queryKey: ["targets", projectId], queryFn: ({ signal }) => delivery.targets(projectId, signal) });
  const deployments = useQuery({
    queryKey: ["deployments", projectId],
    queryFn: ({ signal }) => delivery.deployments(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((d) => ["planned", "approved", "deploying", "deployed", "verifying"].includes(d.state)) ? 3000 : 30_000),
  });
  const [selectedId, setSelectedId] = useState<string | null>(search.get("deployment"));
  const selected = deployments.data?.items.find((d) => d.id === selectedId) ?? null;
  const envName = (id: string) => envs.data?.items.find((e) => e.id === id);
  const targetOf = (id: string) => targets.data?.items.find((t) => t.id === id);
  const [dialog, setDialog] = useState<"approved" | "rejected" | "rollback" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [reason, setReason] = useState("");
  const [health, setHealth] = useState<HealthResult | null>(null);
  const recheck = useMutation({ mutationFn: (id: string) => request<HealthResult>(`v1/projects/${projectId}/delivery/deployments/${id}/health`, { method: "POST" }), onSuccess: setHealth });

  return (
    <div className="space-y-4">
      <PageHeader title="Deployments" description="Environments, deployment plans and their verification. Production always needs an approved release and an explicit plan approval." />
      <CapabilityNotice caps={caps.data} />
      <Panel title="Environments" bodyClassName="p-0">
        <QueryState query={envs} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No environments" description="Owners and admins register an environment below." />}>
          {(d) => (
            <DataTable caption="Environments" rows={d.items} rowKey={(e) => e.id}
              columns={[
                { key: "n", header: "Environment", cell: (e) => e.name },
                { key: "k", header: "Kind", cell: (e) => <Badge tone={e.kind === "production" ? "danger" : e.kind === "staging" ? "warning" : "neutral"}>{e.kind}</Badge> },
                { key: "t", header: "Target", cell: (e) => <span className="text-xs">{targetOf(e.target_id)?.name ?? "—"} <ProviderBadge provider={targetOf(e.target_id)?.provider} /></span> },
                { key: "a", header: "Approval", cell: (e) => <span className="text-xs">{e.kind === "production" || e.requires_approval ? "required" : "not required"}</span>, hideBelow: "sm" },
                { key: "d", header: "Deployers", cell: (e) => <span className="text-xs">{e.kind === "production" ? "admins (always)" : e.deployers}</span>, hideBelow: "md" },
                { key: "r", header: "Rollback", cell: (e) => <span className="text-xs">{e.rollback.replace(/_/g, " ")}</span>, hideBelow: "lg" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <RegisterEnvironment projectId={projectId} caps={caps.data} />
      <RequestDeployment projectId={projectId} environments={envs.data?.items ?? []} />
      <Panel title="Deployment history" bodyClassName="p-0">
        <QueryState query={deployments} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No deployments" />}>
          {(d) => (
            <DataTable caption="Deployments" rows={d.items} rowKey={(x) => x.id} pageSize={20}
              columns={[
                { key: "e", header: "Environment", cell: (x) => <button type="button" className="hover:text-accent" onClick={() => { setHealth(null); setSelectedId(x.id); }}>{envName(x.environment_id)?.name ?? x.plan.environment?.name ?? "—"}</button> },
                { key: "k", header: "Kind", cell: (x) => <Badge>{x.kind}</Badge> },
                { key: "s", header: "State", cell: (x) => <StatusBadge status={x.state} /> },
                { key: "p", header: "Provider", cell: (x) => <ProviderBadge provider={targetOf(x.target_id)?.provider ?? x.plan.target?.provider} /> },
                { key: "h", header: "Health", cell: (x) => (x.health?.status ? <StatusBadge status={x.health.status} /> : "—"), hideBelow: "sm" },
                { key: "w", header: "Created", cell: (x) => <span className="text-xs text-muted">{relativeTime(x.created_at)}</span>, hideBelow: "md" },
              ]} />
          )}
        </QueryState>
      </Panel>
      {selected && (
        <DeploymentDetail
          deployment={selected}
          environment={envName(selected.environment_id)}
          provider={targetOf(selected.target_id)?.provider ?? selected.plan.target?.provider}
          isAdmin={isAdmin}
          health={health}
          onRecheck={() => recheck.mutate(selected.id)}
          rechecking={recheck.isPending}
          onDecide={(d) => { setConfirmed(false); setReason(""); setDialog(d); }}
        />
      )}
      <ConfirmDialog
        open={dialog !== null && selected !== null}
        onClose={() => setDialog(null)}
        title={dialog === "rollback" ? "Roll back this deployment" : dialog === "approved" ? "Approve the deployment plan" : "Reject the deployment plan"}
        confirmLabel={dialog === "rollback" ? "Roll back" : dialog === "approved" ? "Approve plan" : "Reject plan"}
        tone={dialog === "approved" ? "primary" : "danger"}
        canConfirm={dialog === "rollback" ? reason.trim().length >= 5 : dialog === "rejected" || confirmed}
        onConfirm={async () => {
          if (!selected || !dialog) return;
          if (dialog === "rollback") await delivery.rollback(projectId, selected.id, reason.trim());
          else await delivery.approveDeployment(projectId, selected.id, { decision: dialog, plan_sha256: selected.plan_sha256, note: reason.trim() || undefined });
          await client.invalidateQueries({ queryKey: ["deployments", projectId] });
        }}
      >
        {selected && dialog !== "rollback" && (
          <>
            <KeyValue columns={2} items={[
              ["Environment", `${selected.plan.environment?.name} (${selected.plan.environment?.kind})`],
              ["Target", <span key="t">{selected.plan.target?.name} <ProviderBadge provider={selected.plan.target?.provider} /></span>],
              ["Release", String(selected.plan.release_version ?? "")],
              ["Artifact", <Hash key="a" value={selected.artifact_sha256} label="artifact hash" />],
            ]} />
            {selected.plan.target?.provider === "fake" && <Notice tone="warning">This deploys to the deterministic FAKE provider. It is a test deployment, not a real production deployment.</Notice>}
            <p className="text-xs">Exact plan hash: <span className="font-mono break-all">{selected.plan_sha256}</span></p>
            <Field label="Note (optional)">{(p) => <Textarea {...p} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
            {dialog === "approved" && <Checkbox label="I reviewed the plan this decision applies to." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />}
          </>
        )}
        {dialog === "rollback" && (
          <>
            <p>Restores the previous verified deployment in this environment and verifies its health.</p>
            <Notice tone="warning" title="Rollback limitations">Repository commits are not reverted; database or data migrations and external side effects are not undone.</Notice>
            <Field label="Reason" required hint="At least 5 characters; recorded as a rollback approval.">{(p) => <Textarea {...p} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
          </>
        )}
      </ConfirmDialog>
    </div>
  );
}

function DeploymentDetail({ deployment: d, environment, provider, isAdmin, health, onRecheck, rechecking, onDecide }: {
  deployment: Deployment;
  environment: DeliveryEnvironment | undefined;
  provider: string | undefined;
  isAdmin: boolean;
  health: HealthResult | null;
  onRecheck: () => void;
  rechecking: boolean;
  onDecide: (d: "approved" | "rejected" | "rollback") => void;
}) {
  const shownHealth = health ?? (d.health as HealthResult);
  return (
    <Panel
      title={`Deployment to ${environment?.name ?? d.plan.environment?.name ?? "—"}`}
      actions={
        <>
          <StatusBadge status={d.state} />
          {d.provider_deployment_id && <Button size="sm" onClick={onRecheck} disabled={rechecking}><Stethoscope className="size-3.5" aria-hidden /> Re-check health</Button>}
          {["succeeded", "failed", "needs_review"].includes(d.state) && d.kind === "deploy" && <Button size="sm" variant="danger" disabled={!isAdmin} onClick={() => onDecide("rollback")}><RotateCcw className="size-3.5" aria-hidden /> Roll back</Button>}
        </>
      }
    >
      {provider === "fake" && <Notice tone="warning" className="mb-3" title="Fake / test deployment">Executed by the deterministic fake provider. No real environment was changed.</Notice>}
      {d.state === "awaiting_approval" && (
        <Notice tone="warning" className="mb-3" title="This plan is waiting for an owner/admin decision">
          <div className="mt-1 flex gap-2">
            <Button size="sm" variant="primary" disabled={!isAdmin} onClick={() => onDecide("approved")}>Review and approve</Button>
            <Button size="sm" disabled={!isAdmin} onClick={() => onDecide("rejected")}>Reject</Button>
          </div>
        </Notice>
      )}
      <KeyValue columns={3} items={[
        ["Kind", d.kind],
        ["Release", String(d.plan.release_version ?? d.release_id.slice(0, 8))],
        ["Artifact", <Hash key="a" value={d.artifact_sha256} label="artifact hash" />],
        ["Plan hash", <Hash key="p" value={d.plan_sha256} label="plan hash" />],
        ["Approval", d.approval_id ? <Hash key="ap" value={d.approval_id} length={8} label="approval id" /> : d.plan.requires_approval ? "required" : "not required by environment"],
        ["Provider id", d.provider_deployment_id ?? "—"],
        ["Provider status", String((d.status_detail as { provider_state?: string; code?: string }).provider_state ?? (d.status_detail as { code?: string }).code ?? "—")],
        ["Rollback of", d.rollback_of_id ? d.rollback_of_id.slice(0, 8) : "—"],
        ["Completed", formatDateTime(d.completed_at)],
      ]} />
      <div className="mt-4">
        <h3 className="mb-1 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-subtle">Health {shownHealth?.status && <StatusBadge status={shownHealth.status} />}</h3>
        {shownHealth?.status === "INCOMPLETE" && <p className="mb-2 text-xs text-incomplete">No health check was available. INCOMPLETE is never reported as success.</p>}
        {shownHealth?.checks ? <JsonView value={shownHealth.checks} label="Health checks" /> : <p className="text-xs text-muted">Not checked yet.</p>}
      </div>
      {Array.isArray((d.status_detail as { limitations?: string[] }).limitations) && (
        <Notice tone="info" className="mt-3" title="Limitations">{((d.status_detail as { limitations?: string[] }).limitations ?? []).join(" · ")}</Notice>
      )}
    </Panel>
  );
}

function RequestDeployment({ projectId, environments }: { projectId: string; environments: DeliveryEnvironment[] }) {
  const client = useQueryClient();
  const cases = useQuery({ queryKey: ["delivery-cases", projectId, "deployable"], queryFn: ({ signal }) => delivery.cases(projectId, { limit: 100 }, signal) });
  const releases = useQuery({ queryKey: ["releases", projectId], queryFn: ({ signal }) => delivery.releases(projectId, signal) });
  const [releaseId, setReleaseId] = useState("");
  const [envId, setEnvId] = useState("");
  const usable = (releases.data?.items ?? []).filter((r) => ["ready", "approved", "published"].includes(r.state));
  const release = usable.find((r) => r.id === releaseId);
  const env = environments.find((e) => e.id === envId);
  const submit = useMutation({
    mutationFn: () => request<Deployment>(`v1/projects/${projectId}/delivery/cases/${release?.case_id}/deployments`, { method: "POST", body: { release_id: releaseId, environment_id: envId } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["deployments", projectId] }),
  });
  if (!environments.length || !usable.length || !cases.data) return null;
  return (
    <Panel title="Request a deployment" description="Creates a deployment plan; production plans wait for an explicit approval.">
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
        <div className="w-64"><Field label="Release">{(p) => (
          <Select {...p} value={releaseId} onChange={(e) => setReleaseId(e.target.value)} required>
            <option value="">Select a release</option>
            {usable.map((r) => <option key={r.id} value={r.id}>{r.version} ({r.state})</option>)}
          </Select>
        )}</Field></div>
        <div className="w-56"><Field label="Environment">{(p) => (
          <Select {...p} value={envId} onChange={(e) => setEnvId(e.target.value)} required>
            <option value="">Select an environment</option>
            {environments.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.kind})</option>)}
          </Select>
        )}</Field></div>
        <Button type="submit" variant="primary" disabled={!releaseId || !envId || submit.isPending}>Request deployment</Button>
      </form>
      {env?.kind === "production" && release && release.state !== "approved" && <Notice tone="warning" className="mt-3">Production needs an approved release; the backend will refuse this request until the release is approved.</Notice>}
      {submit.isSuccess && <p role="status" className="mt-3 text-xs text-success">Deployment plan created ({submit.data.state}).</p>}
      {submit.error && <Notice tone="danger" className="mt-3" title="The deployment was not requested">{(submit.error as ApiError).detail}</Notice>}
    </Panel>
  );
}
