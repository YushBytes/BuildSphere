"use client";

import { useQueries, useQuery } from "@tanstack/react-query";

import { useWorkspace } from "@/components/providers";

import { itemsOf } from "./api/client";
import { agents, delivery, platform, quality, recovery, runs, sandbox } from "./api/endpoints";
import type { Project } from "./api/types";

export function useProjects(includeArchived = false) {
  const { current } = useWorkspace();
  const orgId = current?.organization.id;
  return useQuery({
    queryKey: ["projects", orgId, includeArchived],
    queryFn: ({ signal }) => platform.projects(orgId as string, includeArchived, signal),
    enabled: Boolean(orgId),
  });
}

export function useProject(projectId: string) {
  return useQuery({ queryKey: ["project", projectId], queryFn: ({ signal }) => platform.project(projectId, signal) });
}

/** A decision waiting for a person, taken from each system's own pending state. */
export interface PendingApproval {
  key: string;
  system: "Engineering Brief" | "Quality plan" | "Sandbox execution" | "Recovery proposal" | "Repository delivery" | "Release" | "Deployment plan" | "Agent tool call";
  project: Project;
  title: string;
  hash: string | null;
  hashLabel: string;
  href: string;
  risk?: string | null;
  createdAt: string | null;
  requirement: string;
}

/** Projects considered for cross-project views (bounded so pages never fan out to every project at once). */
export const MAX_PROJECTS_SCANNED = 12;

async function pendingFor(project: Project, signal: AbortSignal): Promise<{items:PendingApproval[];failedSources:number}> {
  const p = project.id;
  const base = `/projects/${p}`;
  let failedSources = 0;
  const safe = <T,>(promise: Promise<T>, fallback: T) => promise.catch(() => {failedSources += 1;return fallback;});
  const [briefs, qruns, jobs, rcases, dcases, releases, agentApprovals] = await Promise.all([
    safe(runs.list(p, { status: "waiting_approval", limit: 20 }, signal), { items: [], total: 0, limit: 20, offset: 0 }),
    safe(quality.runs(p, { status: "awaiting_approval", limit: 20 }, signal), { items: [], total: 0, limit: 20, offset: 0 }),
    safe(sandbox.executions(p, signal), { items: [], total: 0, limit: 50, offset: 0 }),
    safe(recovery.cases(p, signal), { items: [], total: 0, limit: 50, offset: 0 }),
    safe(delivery.cases(p, { state: "AWAITING_APPROVAL" }, signal), { items: [], total: 0, limit: 50, offset: 0 }),
    safe(delivery.releases(p, signal), { items: [] }),
    safe(agents.projectApprovals(p, "pending", signal), { items: [] }),
  ]);
  const out: PendingApproval[] = [];
  for (const r of briefs.items.filter((r) => r.workflow_type === "engineering_brief")) {
    out.push({ key: `brief:${r.id}`, system: "Engineering Brief", project, title: "Engineering Brief snapshot awaiting approval", hash: null, hashLabel: "snapshot hash",
      href: `${base}/intelligence?run=${r.id}`, createdAt: r.created_at, requirement: "Owner/admin; approves the exact snapshot hash" });
  }
  for (const q of qruns.items) {
    out.push({ key: `quality:${q.id}`, system: "Quality plan", project, title: `Quality run plan (${q.profile.id})`, hash: q.plan_sha256, hashLabel: "plan hash",
      href: `${base}/quality/${q.id}`, createdAt: q.created_at, requirement: "Owner/admin; approves the exact plan hash" });
  }
  for (const j of itemsOf(jobs).filter((j) => j.status === "awaiting_approval")) {
    out.push({ key: `sandbox:${j.id}`, system: "Sandbox execution", project, title: `${j.purpose}: ${j.command.join(" ")}`, hash: j.spec_sha256, hashLabel: "spec hash",
      href: `${base}/sandbox/${j.id}`, createdAt: j.created_at, risk: j.approval_reasons.join(", "), requirement: "Owner/admin; approves the exact job specification" });
  }
  for (const c of itemsOf(rcases).filter((c) => c.state === "AWAITING_APPROVAL")) {
    out.push({ key: `recovery:${c.id}`, system: "Recovery proposal", project, title: c.description, hash: null, hashLabel: "proposal hash",
      href: `${base}/recovery/${c.id}`, createdAt: c.created_at, requirement: "Owner/admin; approves the exact proposal hash" });
  }
  for (const c of itemsOf(dcases)) {
    if (c.stage === "repository") {
      out.push({ key: `delivery:${c.id}`, system: "Repository delivery", project, title: `Change set for ${c.branch}`, hash: c.changeset_sha256, hashLabel: "change-set hash",
        href: `${base}/delivery/${c.id}`, createdAt: c.created_at, requirement: "Owner/admin; approves the exact change-set hash" });
    } else if (c.current_deployment_id) {
      out.push({ key: `deploy:${c.current_deployment_id}`, system: "Deployment plan", project, title: "Deployment plan awaiting approval", hash: null, hashLabel: "plan hash",
        href: `${base}/deployments?deployment=${c.current_deployment_id}`, createdAt: c.created_at, requirement: "Owner/admin; production always requires this approval" });
    }
  }
  for (const r of releases.items.filter((r) => r.state === "ready")) {
    out.push({ key: `release:${r.id}`, system: "Release", project, title: `Release ${r.version} ready for approval`, hash: r.artifact_sha256, hashLabel: "artifact hash",
      href: `${base}/releases?release=${r.id}`, createdAt: r.created_at, requirement: "Owner/admin; required before any production deployment" });
  }
  for (const a of agentApprovals.items) {
    out.push({ key: `agent:${a.id}`, system: "Agent tool call", project, title: `${a.agent_id ?? "Agent"} requests ${String(a.tool ?? "a tool call")}`,
      hash: a.operation_sha256, hashLabel: "operation hash", href: `${base}/agents/${a.execution_id}`, createdAt: a.requested_at,
      requirement: "Owner/admin; approves the exact operation hash" });
  }
  return {items:out,failedSources};
}

export function usePendingApprovals(projects: Project[] | undefined) {
  const scanned = (projects ?? []).filter((p) => !p.is_archived).slice(0, MAX_PROJECTS_SCANNED);
  const results = useQueries({
    queries: scanned.map((project) => ({
      queryKey: ["pending-approvals", project.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => pendingFor(project, signal),
      refetchInterval: 30_000,
    })),
  });
  const items = results.flatMap((r) => r.data?.items ?? []).sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));
  return {
    items,
    loading: results.some((r) => r.isPending),
    errors: results.filter((r) => r.isError || (r.data?.failedSources ?? 0) > 0).length,
    scanned: scanned.length,
    truncated: (projects?.length ?? 0) > scanned.length,
  };
}
