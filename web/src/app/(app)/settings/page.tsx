"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { CapabilityNotice } from "@/components/delivery/capabilities";
import { useRole, useSession, useTheme, useWorkspace } from "@/components/providers";
import { JsonView } from "@/components/ui/code";
import { DataTable } from "@/components/ui/data";
import { Field, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel } from "@/components/ui/primitives";
import { EmptyState, QueryState, Unavailable } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { delivery, platform, quality } from "@/lib/api/endpoints";
import { formatCost, formatDateTime, formatNumber } from "@/lib/format";
import { useProjects } from "@/lib/hooks";

export default function SettingsPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="Settings" description="Your identity, workspace and the capabilities the backend actually provides. Settings without a backend are shown as unavailable." />
      <AccountSection />
      <WorkspaceSection />
      <UsageSection />
      <CapabilitiesSection />
      <Panel title="Appearance"><AppearanceSection /></Panel>
      <Panel title="Notifications"><Unavailable title="Notifications are not available">The backend has no notification service; pending approvals are listed on the Approvals page and the dashboard.</Unavailable></Panel>
    </div>
  );
}

function AccountSection() {
  const { session } = useSession();
  const me = useQuery({ queryKey: ["me"], queryFn: ({ signal }) => platform.me(signal) });
  return (
    <Panel title="Account and identity">
      {session?.development && (
        <Notice tone="warning" className="mb-3" title="Development identity">
          You act as a user chosen on this server without authentication (the X-User-Id development stub). No authentication provider has been selected for BuildSphere; this must not be exposed to real users.
        </Notice>
      )}
      <QueryState query={me} compact>
        {(u) => (
          <KeyValue columns={3} items={[
            ["Name", u.name],
            ["Email", u.email],
            ["User id", <Hash key="id" value={u.id} length={36} label="user id" />],
            ["Identity mode", session?.mode ?? "—"],
            ["Status", u.status],
            ["Created", formatDateTime(u.created_at)],
          ]} />
        )}
      </QueryState>
      <p className="mt-3 text-xs text-muted">The API key and the identity are held by the web server; the browser never receives them and nothing is stored in browser storage except UI preferences (theme, selected workspace).</p>
    </Panel>
  );
}

function WorkspaceSection() {
  const { current, memberships, refetch } = useWorkspace();
  const { role } = useRole();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const members = useQuery({ queryKey: ["members", current?.organization.id], queryFn: ({ signal }) => platform.members(current?.organization.id as string, signal), enabled: Boolean(current) });
  const create = useMutation({
    mutationFn: () => platform.createOrganization({ name: name.trim() }),
    onSuccess: async () => {
      setName("");
      await client.invalidateQueries({ queryKey: ["organizations"] });
      refetch();
    },
  });
  return (
    <Panel title="Workspace">
      {current ? (
        <KeyValue columns={3} items={[["Workspace", current.organization.name], ["Slug", current.organization.slug], ["Your role", <Badge key="r" tone="accent">{role}</Badge>]]} />
      ) : <p className="text-xs text-muted">You are not a member of any workspace.</p>}
      {current && (
        <div className="mt-4">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Members</h3>
          <QueryState query={members} compact>
            {(m) => (
              <DataTable caption="Members" rows={m} rowKey={(x) => x.id}
                columns={[
                  { key: "n", header: "Name", cell: (x) => x.user.name },
                  { key: "e", header: "Email", cell: (x) => x.user.email, hideBelow: "sm" },
                  { key: "r", header: "Role", cell: (x) => <Badge>{x.role}</Badge> },
                ]} />
            )}
          </QueryState>
          <p className="mt-2 text-xs text-muted">Inviting members and changing roles are not available: the backend has no endpoints for them yet.</p>
        </div>
      )}
      <form className="mt-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <div className="w-72"><Field label={memberships.length ? "Create another workspace" : "Create a workspace"}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />}</Field></div>
        <Button type="submit" variant="primary" disabled={!name.trim() || create.isPending}>Create</Button>
      </form>
      {create.error && <Notice tone="danger" className="mt-2">{(create.error as ApiError).detail}</Notice>}
    </Panel>
  );
}

function UsageSection() {
  const { current } = useWorkspace();
  const budgets = useQuery({ queryKey: ["budgets", current?.organization.id], queryFn: ({ signal }) => platform.budgets(current?.organization.id as string, signal), enabled: Boolean(current) });
  return (
    <Panel title="LLM usage budgets" description="Spending limits enforced by the backend for metered model calls (the LLM provider itself is configured on the server and not exposed here).">
      <QueryState query={budgets} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No budgets configured" description="With the enforce policy, model calls are refused until a budget exists (owners/admins set budgets through the API)." />} compact>
        {(b) => (
          <DataTable caption="Budgets" rows={b} rowKey={(x) => x.id}
            columns={[
              { key: "s", header: "Scope", cell: (x) => `${x.scope_type}${x.scope_id ? ` ${x.scope_id.slice(0, 8)}` : ""}` },
              { key: "p", header: "Period", cell: (x) => x.period },
              { key: "r", header: "Requests", cell: (x) => formatNumber(x.limit_requests) },
              { key: "t", header: "Tokens", cell: (x) => formatNumber(x.limit_tokens), hideBelow: "sm" },
              { key: "c", header: "Cost", cell: (x) => (x.limit_cost_micros === null ? "—" : formatCost(x.limit_cost_micros)), hideBelow: "md" },
              { key: "e", header: "Enabled", cell: (x) => (x.enabled ? "yes" : "no") },
            ]} />
        )}
      </QueryState>
    </Panel>
  );
}

function CapabilitiesSection() {
  const projects = useProjects();
  const [projectId, setProjectId] = useState("");
  const pid = projectId || projects.data?.[0]?.id || "";
  const caps = useQuery({ queryKey: ["delivery-capabilities", pid], queryFn: ({ signal }) => delivery.capabilities(pid, signal), enabled: Boolean(pid) });
  const policy = useQuery({ queryKey: ["delivery-policies", pid], queryFn: ({ signal }) => delivery.policies(pid, signal), enabled: Boolean(pid) });
  const qcaps = useQuery({ queryKey: ["quality-capabilities", pid], queryFn: ({ signal }) => quality.capabilities(pid, signal), enabled: Boolean(pid) });
  const repos = useQuery({ queryKey: ["delivery-repos", pid], queryFn: ({ signal }) => delivery.repositories(pid, signal), enabled: Boolean(pid) });
  if (!projects.data?.length) return <Panel title="Capabilities and delivery configuration"><p className="text-xs text-muted">Create a project to inspect its capabilities.</p></Panel>;
  return (
    <Panel
      title="Capabilities and delivery configuration"
      description="Reported by the backend for the selected project"
      actions={
        <Select value={pid} onChange={(e) => setProjectId(e.target.value)} className="w-56" aria-label="Project">
          {projects.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      }
    >
      <div className="space-y-4">
        <CapabilityNotice caps={caps.data} />
        <div className="grid gap-4 lg:grid-cols-2">
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Delivery policy {policy.data ? `(${policy.data.effective_version})` : ""}</h3>
            <QueryState query={policy} compact>{(p) => <JsonView value={p.effective} label="Effective delivery policy" />}</QueryState>
            <p className="mt-1 text-xs text-muted">Policies are versioned and changed by owners/admins through the API; every change is audited.</p>
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Quality Guardian capabilities</h3>
            <QueryState query={qcaps} compact>{(q) => <JsonView value={{ sandbox_available: q.sandbox_available, runtime_profile: q.runtime_profile, advisory_database: q.advisory_database, support: q.support }} label="Quality capabilities" />}</QueryState>
          </div>
        </div>
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Repository connections</h3>
          <QueryState query={repos} isEmpty={(d) => d.items.length === 0} empty={<p className="text-xs text-muted">None connected.</p>} compact>
            {(r) => <ul className="space-y-1 text-xs">{r.items.map((x) => <li key={x.id}><span className="font-mono">{x.full_name}</span> · {x.provider === "fake" ? <Badge tone="incomplete">fake · not live</Badge> : x.provider} · {x.status}</li>)}</ul>}
          </QueryState>
        </div>
      </div>
    </Panel>
  );
}

function AppearanceSection() {
  const { theme, setTheme } = useTheme();
  return (
    <label className="flex items-center gap-3 text-[13px]">
      Theme
      <Select value={theme} onChange={(e) => setTheme(e.target.value as "dark" | "light")} className="w-40">
        <option value="dark">Dark</option>
        <option value="light">Light</option>
      </Select>
    </label>
  );
}
