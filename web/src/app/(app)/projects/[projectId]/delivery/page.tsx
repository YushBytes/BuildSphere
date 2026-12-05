"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { CapabilityNotice, ProviderBadge, useDeliveryCapabilities } from "@/components/delivery/capabilities";
import { useRole } from "@/components/providers";
import { DataTable } from "@/components/ui/data";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { ApiError, itemsOf, request } from "@/lib/api/client";
import { delivery, quality, repository } from "@/lib/api/endpoints";
import { formatDateTime, relativeTime } from "@/lib/format";

export default function DeliveryPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const caps = useDeliveryCapabilities(projectId);
  const cases = useQuery({
    queryKey: ["delivery-cases", projectId],
    queryFn: ({ signal }) => delivery.cases(projectId, { limit: 100 }, signal),
    refetchInterval: (q) => (q.state.data?.items.some((c) => ["CREATED", "VALIDATING", "APPROVED", "PREPARING", "REPOSITORY_UPDATED", "COMMITTED", "RELEASE_PREPARED", "BUILDING", "DEPLOYING", "DEPLOYED", "VERIFYING"].includes(c.state)) ? 4000 : 30_000),
  });
  const repos = useQuery({ queryKey: ["delivery-repos", projectId], queryFn: ({ signal }) => delivery.repositories(projectId, signal) });
  return (
    <div className="space-y-4">
      <PageHeader title="Delivery" description="Verified changes to a dedicated branch, releases built in the sandbox, and authorized deployments. Every step needs an exact approval." />
      <CapabilityNotice caps={caps.data} />
      <NewCase projectId={projectId} />
      <Panel title="Delivery cases" bodyClassName="p-0">
        <QueryState query={cases} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No delivery cases" description="A delivery starts from a quality run whose gate passed on the exact revision." />}>
          {(d) => (
            <DataTable caption="Delivery cases" rows={d.items} rowKey={(c) => c.id} rowHref={(c) => `/projects/${projectId}/delivery/${c.id}`} pageSize={20}
              columns={[
                { key: "b", header: "Branch", cell: (c) => <span className="font-mono text-xs">{c.branch}</span> },
                { key: "s", header: "State", cell: (c) => <StatusBadge status={c.state} /> },
                { key: "st", header: "Stage", cell: (c) => <Badge>{c.stage}</Badge>, hideBelow: "sm" },
                { key: "f", header: "Blocked by", cell: (c) => <span className="text-xs text-danger">{c.failure_code ?? ""}</span>, hideBelow: "md" },
                { key: "w", header: "Created", cell: (c) => <span className="text-xs text-muted">{relativeTime(c.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <Panel title="Repository connections" bodyClassName="p-0">
        <QueryState query={repos} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No repositories connected" description="Owners and admins connect a repository below." />}>
          {(d) => (
            <DataTable caption="Repository connections" rows={d.items} rowKey={(r) => r.id}
              columns={[
                { key: "n", header: "Repository", cell: (r) => <span className="font-mono text-xs">{r.full_name}</span> },
                { key: "p", header: "Provider", cell: (r) => <ProviderBadge provider={r.provider} /> },
                { key: "d", header: "Default branch", cell: (r) => <span className="font-mono text-xs">{r.default_branch}</span>, hideBelow: "sm" },
                { key: "c", header: "Credential", cell: (r) => <span className="text-xs text-muted">{r.credential_ref_set ? "reference set (value never shown)" : "none (public reads only)"}</span>, hideBelow: "md" },
                { key: "s", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
              ]} />
          )}
        </QueryState>
      </Panel>
      <ConnectRepository projectId={projectId} />
    </div>
  );
}

/** Connects a repository through POST /delivery/repositories. Offers only providers the backend reports as available. */
function ConnectRepository({ projectId }: { projectId: string }) {
  const { isAdmin } = useRole();
  const client = useQueryClient();
  const caps = useDeliveryCapabilities(projectId);
  const snapshots = useQuery({ queryKey: ["snapshots", projectId], queryFn: ({ signal }) => repository.snapshots(projectId, signal) });
  const [provider, setProvider] = useState<"github" | "fake">("github");
  const [owner, setOwner] = useState("");
  const [name, setName] = useState("");
  const [credentialRef, setCredentialRef] = useState("");
  const [seed, setSeed] = useState("");
  const connect = useMutation({
    mutationFn: () =>
      request(`v1/projects/${projectId}/delivery/repositories`, {
        method: "POST",
        body: { provider, owner: owner.trim(), name: name.trim(), ...(credentialRef.trim() ? { credential_ref: credentialRef.trim() } : {}), ...(provider === "fake" && seed ? { seed_snapshot_id: seed } : {}) },
      }),
    onSuccess: async () => {
      setOwner("");
      setName("");
      setCredentialRef("");
      await client.invalidateQueries({ queryKey: ["delivery-repos", projectId] });
    },
  });
  if (!isAdmin) return null;
  const fakeAvailable = Boolean((caps.data?.repository_providers.fake as { available?: boolean } | undefined)?.available);
  return (
    <Panel title="Connect a repository" description="Owners and admins only. GitHub access without a credential reference is read-only; writes need a secret provider (none is configured in production).">
      <form className="grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); connect.mutate(); }}>
        <Field label="Provider">{(p) => (
          <Select {...p} value={provider} onChange={(e) => setProvider(e.target.value as "github" | "fake")}>
            <option value="github">GitHub</option>
            {fakeAvailable && <option value="fake">Fake (deterministic test provider, not live)</option>}
          </Select>
        )}</Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Owner" required>{(p) => <Input {...p} value={owner} onChange={(e) => setOwner(e.target.value)} required />}</Field>
          <Field label="Name" required>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} required />}</Field>
        </div>
        {provider === "github" && (
          <Field label="Credential reference (optional)" hint="A reference such as vault:team/repo, resolved by the server's secret provider. Never paste a token: token-like values are refused.">
            {(p) => <Input {...p} value={credentialRef} onChange={(e) => setCredentialRef(e.target.value)} className="font-mono" autoComplete="off" />}
          </Field>
        )}
        {provider === "fake" && (
          <Field label="Seed from snapshot (optional)" hint="Creates the fake repository from a snapshot's files (development and tests only).">{(p) => (
            <Select {...p} value={seed} onChange={(e) => setSeed(e.target.value)}>
              <option value="">No seed (the fake repository must already exist)</option>
              {itemsOf(snapshots.data).map((s) => <option key={s.id} value={s.id}>{s.repository_url ?? s.source_type} · {formatDateTime(s.created_at)}</option>)}
            </Select>
          )}</Field>
        )}
        {connect.error && <div className="md:col-span-2"><Notice tone="danger" title="The repository was not connected">{(connect.error as ApiError).detail}</Notice></div>}
        {connect.isSuccess && <p role="status" className="text-xs text-success md:col-span-2">Repository connected.</p>}
        <div className="md:col-span-2"><Button type="submit" variant="primary" disabled={!owner.trim() || !name.trim() || connect.isPending}>Connect repository</Button></div>
      </form>
    </Panel>
  );
}

function NewCase({ projectId }: { projectId: string }) {
  const router = useRouter();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const runs = useQuery({ queryKey: ["quality-runs", projectId, "completed"], queryFn: ({ signal }) => quality.runs(projectId, { status: "completed", limit: 50 }, signal) });
  const repos = useQuery({ queryKey: ["delivery-repos", projectId], queryFn: ({ signal }) => delivery.repositories(projectId, signal) });
  const [runId, setRunId] = useState("");
  const [repoId, setRepoId] = useState("");
  const [branch, setBranch] = useState("");
  const [waiver, setWaiver] = useState("");
  const selected = runs.data?.items.find((r) => r.id === runId);
  const create = useMutation({
    mutationFn: () =>
      request<{ id: string }>(`v1/projects/${projectId}/delivery/cases`, {
        method: "POST",
        body: { quality_run_id: runId, repository_id: repoId, ...(branch.trim() ? { branch: branch.trim() } : {}), ...(waiver.trim() ? { gate_waiver_reason: waiver.trim() } : {}) },
      }),
    onSuccess: async (c) => {
      await client.invalidateQueries({ queryKey: ["delivery-cases", projectId] });
      router.push(`/projects/${projectId}/delivery/${c.id}`);
    },
  });
  if (!repos.data?.items.length || !runs.data?.items.length) return null;
  return (
    <Panel title="Start a delivery" description="Eligibility is decided by deterministic rules on the backend; a failing gate blocks delivery.">
      <form className="grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <Field label="Verified quality run">{(p) => (
          <Select {...p} value={runId} onChange={(e) => setRunId(e.target.value)} required>
            <option value="">Select a run</option>
            {runs.data.items.map((r) => <option key={r.id} value={r.id}>{r.gate_outcome ?? "?"} · {r.profile.id} · {formatDateTime(r.created_at)}</option>)}
          </Select>
        )}</Field>
        <Field label="Repository">{(p) => (
          <Select {...p} value={repoId} onChange={(e) => setRepoId(e.target.value)} required>
            <option value="">Select a repository</option>
            {repos.data.items.filter((r) => r.status === "active").map((r) => <option key={r.id} value={r.id}>{r.full_name} ({r.provider})</option>)}
          </Select>
        )}</Field>
        <Field label="Branch (optional)" hint="Default: a new buildsphere/delivery-<id> branch. The default branch is refused unless the policy allows it.">{(p) => <Input {...p} value={branch} onChange={(e) => setBranch(e.target.value)} className="font-mono" />}</Field>
        {selected && selected.gate_outcome !== "PASS" && (
          <Field label="Gate waiver reason (owner/admin, policy must allow waivers)" hint="Audited and shown in every report. Leave empty to let eligibility block the delivery.">
            {(p) => <Textarea {...p} rows={2} value={waiver} onChange={(e) => setWaiver(e.target.value)} disabled={!isAdmin} />}
          </Field>
        )}
        {selected && selected.gate_outcome !== "PASS" && <div className="md:col-span-2"><Notice tone="warning">The selected run&apos;s gate is {selected.gate_outcome}. Without an audited waiver the backend will reject this delivery.</Notice></div>}
        {create.error && <div className="md:col-span-2"><Notice tone="danger" title="The delivery was not started">{(create.error as ApiError).detail}</Notice></div>}
        <div className="md:col-span-2"><Button type="submit" variant="primary" disabled={!runId || !repoId || create.isPending}>Start delivery</Button></div>
      </form>
    </Panel>
  );
}
