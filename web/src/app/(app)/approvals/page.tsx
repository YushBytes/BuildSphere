"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { useRole } from "@/components/providers";
import { Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Hash, Notice, Panel } from "@/components/ui/primitives";
import { EmptyState, LoadingBlock, QueryState } from "@/components/ui/states";
import { relativeTime } from "@/lib/format";
import { MAX_PROJECTS_SCANNED, usePendingApprovals, useProjects } from "@/lib/hooks";

/**
 * Pending decisions from every system that has one. Each item links to the page that shows the exact diff, plan or
 * specification and records the decision through that system's own endpoint, with confirmation. This page never
 * approves anything itself and never marks anything approved before the backend confirms it.
 */
export default function ApprovalsPage() {
  const projects = useProjects();
  const pending = usePendingApprovals(projects.data);
  const { role } = useRole();
  const [system, setSystem] = useState("");
  const systems = useMemo(() => [...new Set(pending.items.map((p) => p.system))].sort(), [pending.items]);
  const visible = pending.items.filter((p) => !system || p.system === system);
  return (
    <div className="space-y-4">
      <PageHeader title="Approvals" description="Decisions waiting for a person across Intelligence, Quality, the Sandbox, Recovery, Delivery, Releases, Deployments and Agents. Agents never approve." />
      <Notice tone="info">
        Every approval binds to an exact hash of what will happen. Open an item to review the exact diff or plan; the decision is recorded under your identity by the owning system, which also checks your role (yours here: {role ?? "unknown"}).
      </Notice>
      {pending.truncated && <Notice tone="warning">Showing approvals for the {MAX_PROJECTS_SCANNED} most recent active projects; open other projects to see theirs.</Notice>}
      {pending.errors > 0 && <Notice tone="warning">{pending.errors} project(s) could not be checked; their approvals may be missing here.</Notice>}
      <Panel bodyClassName="p-0">
        <div className="flex items-center gap-2 border-b border-border px-3 py-2.5 text-xs text-muted">
          <label className="flex items-center gap-2">System
            <Select value={system} onChange={(e) => setSystem(e.target.value)} className="w-52">
              <option value="">All</option>
              {systems.map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </label>
          <span className="ml-auto tabular">{visible.length} pending</span>
        </div>
        <QueryState query={projects} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No projects" />}>
          {() => (pending.loading && pending.items.length === 0 ? <div className="p-4"><LoadingBlock rows={4} /></div> : visible.length === 0 ? (
            <EmptyState title={pending.errors ? "No approvals returned from available systems" : "Nothing is waiting for a decision"} description="Approvals are checked every 30 seconds. Open a project to review an unavailable system." />
          ) : (
            <ul className="divide-y divide-border">
              {visible.map((a) => (
                <li key={a.key} className="grid gap-2 px-4 py-3 md:grid-cols-[180px_1fr_auto] md:items-center">
                  <div className="flex flex-wrap items-center gap-1.5"><Badge tone="warning">{a.system}</Badge>{a.risk && <Badge title="Why approval is needed">{a.risk}</Badge>}</div>
                  <div className="min-w-0">
                    <p className="truncate text-[13px] text-fg">{a.title}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {a.project.name} · {a.createdAt ? `requested ${relativeTime(a.createdAt)}` : ""} · {a.requirement}
                      {a.hash && <> · {a.hashLabel} <Hash value={a.hash} label={a.hashLabel} /></>}
                    </p>
                  </div>
                  <Link href={a.href} className="inline-flex h-8 items-center gap-1.5 justify-self-start rounded-md border border-border bg-surface-2 px-3 text-[13px] hover:bg-surface-3 md:justify-self-end">
                    Review <ArrowRight className="size-3.5" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          ))}
        </QueryState>
      </Panel>
    </div>
  );
}
