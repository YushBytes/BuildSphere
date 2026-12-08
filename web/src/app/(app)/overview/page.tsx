"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import { ArrowRight, FolderPlus } from "lucide-react";
import Link from "next/link";

import { useWorkspace } from "@/components/providers";
import { DataTable } from "@/components/ui/data";
import { PageHeader } from "@/components/ui/page";
import { Badge, ButtonLink, Hash, Panel, Stat, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingBlock, QueryState } from "@/components/ui/states";
import { itemsOf } from "@/lib/api/client";
import { delivery, platform, quality, recovery, runs } from "@/lib/api/endpoints";
import type { Project } from "@/lib/api/types";
import { humanize, relativeTime } from "@/lib/format";
import { usePendingApprovals, useProjects } from "@/lib/hooks";

const HEALTH_PROJECTS = 6;

async function projectHealth(project: Project, signal: AbortSignal) {
  const p = project.id;
  const [running, qruns, rcases, dcases, deps] = await Promise.all([
    runs.list(p, { status: "running", limit: 5 }, signal).catch(() => null),
    quality.runs(p, { limit: 1 }, signal).catch(() => null),
    recovery.cases(p, signal).catch(() => null),
    delivery.cases(p, { limit: 5 }, signal).catch(() => null),
    delivery.deployments(p, signal).catch(() => null),
  ]);
  return {
    project,
    running: running?.total ?? null,
    runningRuns: running?.items ?? [],
    latestQuality: qruns?.items[0] ?? null,
    qualityAvailable: qruns !== null,
    openRecovery: rcases ? itemsOf(rcases).filter((c) => !["VERIFIED", "CANCELLED", "ROLLED_BACK", "REJECTED"].includes(c.state)).length : null,
    deliveries: itemsOf(dcases),
    deployments: deps?.items ?? [],
    deliveryAvailable: dcases !== null,
    deploymentsAvailable: deps !== null,
  };
}

export default function DashboardPage() {
  const { current, memberships, loading: wsLoading, error: wsError, refetch } = useWorkspace();
  const projects = useProjects();
  const active = (projects.data ?? []).filter((p) => !p.is_archived);
  const health = useQueries({
    queries: active.slice(0, HEALTH_PROJECTS).map((project) => ({
      queryKey: ["project-health", project.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => projectHealth(project, signal),
      refetchInterval: 20_000,
    })),
  });
  const approvals = usePendingApprovals(projects.data);
  const audit = useQuery({
    queryKey: ["org-audit", current?.organization.id],
    queryFn: ({ signal }) => platform.organizationAudit(current?.organization.id as string, signal),
    enabled: Boolean(current),
  });

  if (wsLoading) return <LoadingBlock rows={6} label="Loading workspace" />;
  if (wsError) return <ErrorState error={wsError} onRetry={refetch} />;
  if (!memberships.length) return <NoWorkspace />;

  const rows = health.map((h) => h.data).filter((h): h is NonNullable<typeof h> => Boolean(h));
  const runningTotal = rows.reduce((s, h) => s + (h.running ?? 0), 0);
  const recoveryTotal = rows.reduce((s, h) => s + (h.openRecovery ?? 0), 0);
  const gates = rows.map((h) => h.latestQuality?.gate_outcome).filter(Boolean);
  const failing = gates.filter((g) => g !== "PASS").length;
  const recentDeliveries = rows.flatMap((h) => h.deliveries.map((d) => ({ ...d, project: h.project }))).sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 6);
  const recentDeployments = rows.flatMap((h) => h.deployments.map((d) => ({ ...d, project: h.project }))).sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 6);
  const partial = active.length > HEALTH_PROJECTS;
  const loadingHealth = health.some(h => h.isPending);
  const missingHealth = health.some(h => h.isError) || rows.length < Math.min(active.length, HEALTH_PROJECTS);
  const runningUnknown = missingHealth || rows.some(h => h.running === null);
  const recoveryUnknown = missingHealth || rows.some(h => h.openRecovery === null);
  const qualityUnknown = missingHealth || rows.some(h => !h.qualityAvailable);
  const deliveryUnknown = missingHealth || rows.some(h => !h.deliveryAvailable);
  const deploymentUnknown = missingHealth || rows.some(h => !h.deploymentsAvailable);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Dashboard"
        description={`What is running, what needs your attention and how healthy your code is in ${current?.organization.name ?? "this workspace"}.`}
        actions={<ButtonLink href="/projects/new" variant="primary"><FolderPlus className="size-4" aria-hidden /> New project</ButtonLink>}
      />
      <QueryState query={projects} isEmpty={(d) => d.filter((p) => !p.is_archived).length === 0} empty={<FirstProject />}>
        {() => (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <Stat label="Projects" value={projects.data?.length ?? 0} hint={`${active.length} active`} href="/projects" />
              <Stat label="Running workflows" value={health.some((h) => h.isPending) ? "…" : runningTotal} tone={runningTotal ? "info" : undefined} hint={partial ? `first ${HEALTH_PROJECTS} projects` : "Boom runs"} />
              <Stat label="Pending approvals" value={approvals.loading ? "…" : approvals.items.length} tone={approvals.items.length ? "warning" : undefined} href="/approvals" hint="need a decision" />
              <Stat label="Quality gates not passing" value={health.some((h) => h.isPending) ? "…" : failing} tone={failing ? "danger" : undefined} hint={`${gates.length} latest gate${gates.length === 1 ? "" : "s"} checked`} />
              <Stat label="Open recovery cases" value={health.some((h) => h.isPending) ? "…" : recoveryTotal} tone={recoveryTotal ? "warning" : undefined} hint="not yet verified or closed" />
            </div>
            {(runningUnknown || recoveryUnknown || qualityUnknown || approvals.errors > 0) && !loadingHealth && <p role="status" className="text-xs text-warning">Some systems could not be checked. Unavailable totals are shown as —.</p>}
            {partial && (
              <p className="text-xs text-muted">Health figures cover the {HEALTH_PROJECTS} most recent active projects; open a project for its full status.</p>
            )}
            <div className="grid gap-4 xl:grid-cols-3">
              <Panel title="Needs your attention" description="Pending decisions across systems" className="xl:col-span-2" actions={<Link href="/approvals" className="text-xs text-accent">All approvals</Link>}>
                {approvals.loading ? <LoadingBlock rows={3} /> : approvals.items.length === 0 ? (
                  <EmptyState title={approvals.errors ? "Some approvals could not be checked" : "Nothing is waiting for you"} description="Approvals for briefs, plans, executions, repairs, deliveries, releases and deployments appear here." />
                ) : (
                  <ul className="divide-y divide-border">
                    {approvals.items.slice(0, 6).map((a) => (
                      <li key={a.key} className="flex items-center gap-3 py-2">
                        <Badge tone="warning">{a.system}</Badge>
                        <Link href={a.href} className="min-w-0 flex-1 truncate text-[13px] hover:text-accent">{a.title}</Link>
                        <span className="hidden text-xs text-muted sm:inline">{a.project.name}</span>
                        <ArrowRight className="size-3.5 text-subtle" aria-hidden />
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
              <Panel title="Next steps" description="Suggested from your projects' state">
                <NextSteps rows={rows} pending={approvals.items.length} />
              </Panel>
            </div>
            <Panel title="Project health" description="Latest quality gate, running work and recovery per project" bodyClassName="p-0">
              {health.some((h) => h.isPending) && rows.length === 0 ? <div className="p-4"><LoadingBlock rows={3} /></div> : (
                <DataTable
                  caption="Project health"
                  rows={rows}
                  rowKey={(r) => r.project.id}
                  rowHref={(r) => `/projects/${r.project.id}`}
                  columns={[
                    { key: "name", header: "Project", cell: (r) => r.project.name },
                    { key: "gate", header: "Quality gate", cell: (r) => (r.latestQuality ? <StatusBadge status={r.latestQuality.gate_outcome ?? r.latestQuality.status} /> : <span className="text-xs text-subtle">{r.qualityAvailable ? "No runs" : "Unavailable"}</span>) },
                    { key: "running", header: "Running", cell: (r) => <span className="tabular">{r.running ?? "—"}</span> },
                    { key: "recovery", header: "Open recovery", cell: (r) => <span className="tabular">{r.openRecovery ?? "—"}</span>, hideBelow: "sm" },
                    { key: "delivery", header: "Latest delivery", cell: (r) => (r.deliveries[0] ? <StatusBadge status={r.deliveries[0].state} /> : <span className="text-xs text-subtle">{r.deliveryAvailable ? "None" : "Unavailable"}</span>), hideBelow: "md" },
                  ]}
                />
              )}
            </Panel>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Recent deliveries" bodyClassName="p-0">
                {deliveryUnknown && <p role="status" className="p-3 text-xs text-warning">Some delivery records could not be loaded.</p>}
                {recentDeliveries.length === 0 ? <EmptyState title={deliveryUnknown ? "Delivery history is incomplete" : "No deliveries yet"} description="Delivery cases start from a verified quality run." /> : (
                  <DataTable caption="Recent deliveries" rows={recentDeliveries} rowKey={(d) => d.id} rowHref={(d) => `/projects/${d.project.id}/delivery/${d.id}`}
                    columns={[
                      { key: "branch", header: "Branch", cell: (d) => <span className="font-mono text-xs">{d.branch}</span> },
                      { key: "state", header: "State", cell: (d) => <StatusBadge status={d.state} /> },
                      { key: "project", header: "Project", cell: (d) => d.project.name, hideBelow: "sm" },
                      { key: "when", header: "Created", cell: (d) => <span className="text-xs text-muted">{relativeTime(d.created_at)}</span>, hideBelow: "md" },
                    ]} />
                )}
              </Panel>
              <Panel title="Recent deployments" description="Fake-provider deployments are labelled; no live deployment provider is integrated" bodyClassName="p-0">
                {deploymentUnknown && <p role="status" className="p-3 text-xs text-warning">Some deployment records could not be loaded.</p>}
                {recentDeployments.length === 0 ? <EmptyState title={deploymentUnknown ? "Deployment history is incomplete" : "No deployments yet"} /> : (
                  <DataTable caption="Recent deployments" rows={recentDeployments} rowKey={(d) => d.id} rowHref={(d) => `/projects/${d.project.id}/deployments?deployment=${d.id}`}
                    columns={[
                      { key: "env", header: "Environment", cell: (d) => d.plan.environment?.name ?? (d.kind === "rollback" ? "rollback" : "—") },
                      { key: "state", header: "State", cell: (d) => <StatusBadge status={d.state} /> },
                      { key: "provider", header: "Provider", cell: (d) => (d.plan.target?.provider === "fake" ? <Badge tone="incomplete">fake · not live</Badge> : <span>{d.plan.target?.provider ?? "—"}</span>) },
                      { key: "health", header: "Health", cell: (d) => (d.health?.status ? <StatusBadge status={d.health.status} /> : "—"), hideBelow: "sm" },
                    ]} />
                )}
              </Panel>
            </div>
            <Panel title="Recent activity" description="Audit records in this workspace" actions={<Link href="/activity" className="text-xs text-accent">All activity</Link>} bodyClassName="p-0">
              <QueryState query={audit} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No activity recorded yet" />}>
                {(logs) => (
                  <ul className="divide-y divide-border">
                    {logs.slice(0, 8).map((l) => (
                      <li key={l.id} className="flex items-center gap-3 px-4 py-2 text-[13px]">
                        <span className="font-mono text-xs text-accent">{l.action}</span>
                        <span className="min-w-0 flex-1 truncate text-muted">{humanize(l.resource_type)} <Hash value={l.resource_id} length={8} label="resource id" /></span>
                        <span className="text-xs text-subtle">{relativeTime(l.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </QueryState>
            </Panel>
          </>
        )}
      </QueryState>
    </div>
  );
}

function NextSteps({ rows, pending }: { rows: Awaited<ReturnType<typeof projectHealth>>[]; pending: number }) {
  const steps: { text: string; href: string }[] = [];
  if (pending) steps.push({ text: `Review ${pending} pending approval${pending === 1 ? "" : "s"}`, href: "/approvals" });
  for (const r of rows) {
    if (!r.latestQuality && r.qualityAvailable) steps.push({ text: `Verify ${r.project.name} with Quality Guardian`, href: `/projects/${r.project.id}/quality` });
    else if (r.latestQuality && r.latestQuality.gate_outcome && r.latestQuality.gate_outcome !== "PASS") steps.push({ text: `Investigate the ${r.latestQuality.gate_outcome} gate in ${r.project.name}`, href: `/projects/${r.project.id}/quality/${r.latestQuality.id}` });
    if (steps.length >= 5) break;
  }
  if (!steps.length) steps.push({ text: "Describe a new idea in BuildSphere Intelligence", href: rows[0] ? `/projects/${rows[0].project.id}/intelligence` : "/projects/new" });
  return (
    <ol className="space-y-2">
      {steps.map((s) => (
        <li key={s.text}>
          <Link href={s.href} className="flex items-center gap-2 text-[13px] text-fg hover:text-accent">
            <ArrowRight className="size-3.5 text-subtle" aria-hidden /> {s.text}
          </Link>
        </li>
      ))}
    </ol>
  );
}

function FirstProject() {
  return (
    <Panel title="Welcome to BuildSphere">
      <div className="grid gap-4 md:grid-cols-3">
        {[
          ["1. Create a project", "A project holds an idea, a repository, its workflows and its deliveries."],
          ["2. Describe or import", "Submit an idea to BuildSphere Intelligence, or import a repository for Project Intelligence."],
          ["3. Verify and deliver", "Quality Guardian verifies, the Recovery Engine repairs, the Delivery Platform ships, with your approval at each step."],
        ].map(([t, d]) => (
          <div key={t} className="rounded-md border border-border bg-surface-2 p-3">
            <p className="text-[13px] font-medium">{t}</p>
            <p className="mt-1 text-xs text-muted">{d}</p>
          </div>
        ))}
      </div>
      <div className="mt-4">
        <ButtonLink href="/projects/new" variant="primary"><FolderPlus className="size-4" aria-hidden /> Create your first project</ButtonLink>
      </div>
    </Panel>
  );
}

function NoWorkspace() {
  return (
    <div className="space-y-5">
      <PageHeader title="Dashboard" />
      <Panel title="Create a workspace">
        <p className="mb-3 text-[13px] text-muted">You are not a member of any workspace (organization) yet. Create one to start a project.</p>
        <ButtonLink href="/settings" variant="primary">Create a workspace</ButtonLink>
      </Panel>
    </div>
  );
}
