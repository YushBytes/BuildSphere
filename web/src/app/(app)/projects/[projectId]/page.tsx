"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Pencil } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { PROJECT_NAV } from "@/components/shell/nav";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Button, Hash, KeyValue, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { intelligence, platform, quality, runs } from "@/lib/api/endpoints";
import { formatDateTime, humanize, relativeTime } from "@/lib/format";
import { useProject } from "@/lib/hooks";
import { ProjectJourney } from "@/components/project-journey";
import { DecisionJournal } from "@/components/decision-journal";

export default function ProjectOverviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const project = useProject(projectId);
  const { isAdmin } = useRole();
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const latestRuns = useQuery({ queryKey: ["runs", projectId, "recent"], queryFn: ({ signal }) => runs.list(projectId, { limit: 5 }, signal) });
  const latestQuality = useQuery({ queryKey: ["quality-runs", projectId, "latest"], queryFn: ({ signal }) => quality.runs(projectId, { limit: 1 }, signal) });
  const intel = useQuery({ queryKey: ["intelligence", projectId], queryFn: ({ signal }) => intelligence.overview(projectId, signal) });
  const audit = useQuery({ queryKey: ["project-audit", projectId], queryFn: ({ signal }) => platform.projectAudit(projectId, signal) });
  const save = useMutation({
    mutationFn: () => platform.updateProject(projectId, { name: name.trim(), description: description.trim() || null }),
    onSuccess: (p) => {
      client.setQueryData(["project", projectId], p);
      void client.invalidateQueries({ queryKey: ["projects"] });
      setEditing(false);
    },
  });

  return (
    <QueryState query={project}>
      {(p) => (
        <div className="space-y-5">
          <PageHeader
            title={p.name}
            status={<StatusBadge status={p.is_archived ? "archived" : p.status} />}
            description={p.description || "No description."}
            actions={
              <>
                <Button onClick={() => { setName(p.name); setDescription(p.description ?? ""); setEditing(true); }}>
                  <Pencil className="size-3.5" aria-hidden /> Edit
                </Button>
                {isAdmin && !p.is_archived && (
                  <Button variant="danger" onClick={() => setArchiving(true)}><Archive className="size-3.5" aria-hidden /> Archive</Button>
                )}
              </>
            }
          />
          {editing && (
            <Panel title="Edit project">
              <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
                <Field label="Name" required>{(f) => <Input {...f} value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />}</Field>
                <Field label="Description">{(f) => <Textarea {...f} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />}</Field>
                {save.error && <p role="alert" className="text-xs text-danger">{(save.error as Error).message}</p>}
                <div className="flex gap-2">
                  <Button type="submit" variant="primary" disabled={!name.trim() || save.isPending}>Save</Button>
                  <Button onClick={() => setEditing(false)}>Cancel</Button>
                </div>
              </form>
            </Panel>
          )}
          <ProjectJourney projectId={projectId}/>
          <DecisionJournal key={projectId} projectId={projectId}/>
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Project" className="lg:col-span-1">
              <KeyValue columns={1} items={[
                ["Id", <Hash key="id" value={p.id} length={36} label="project id" />],
                ["Slug", <span key="s" className="font-mono text-xs">{p.slug}</span>],
                ["Created", formatDateTime(p.created_at)],
                ["Updated", relativeTime(p.updated_at)],
              ]} />
            </Panel>
            <Panel title="Lifecycle" className="lg:col-span-2" description="Where this project stands in each system">
              <ul className="grid gap-2 sm:grid-cols-2">
                <LifecycleItem href={`/projects/${projectId}/intelligence`} label="Intelligence" state={intel.data ? (intel.data.idea_revision ? `Idea r${intel.data.idea_revision} · ${intel.data.clarifications.open} open questions` : "No idea submitted") : intel.isError ? "Unavailable" : "…"} />
                <LifecycleItem href={`/projects/${projectId}/quality`} label="Quality" state={latestQuality.data ? (latestQuality.data.items[0]?.gate_outcome ? `Latest gate: ${latestQuality.data.items[0].gate_outcome}` : latestQuality.data.items[0] ? humanize(latestQuality.data.items[0].status) : "No quality runs") : latestQuality.isError ? "Unavailable" : "…"} status={latestQuality.data?.items[0]?.gate_outcome ?? undefined} />
                <LifecycleItem href={`/projects/${projectId}/workflows`} label="Workflows" state={latestRuns.data ? `${latestRuns.data.total} runs` : "…"} />
                {PROJECT_NAV.filter((n) => !["intelligence", "quality", "workflows"].includes(n.projectPath ?? "")).map((n) => (
                  <LifecycleItem key={n.label} href={`/projects/${projectId}/${n.projectPath}`} label={n.label} state={n.description} />
                ))}
              </ul>
            </Panel>
          </div>
          <Panel title="Recent workflow runs" bodyClassName="p-0">
            <QueryState query={latestRuns} isEmpty={(d) => d.items.length === 0} compact>
              {(d) => (
                <ul className="divide-y divide-border">
                  {d.items.map((r) => (
                    <li key={r.id} className="flex items-center gap-3 px-4 py-2 text-[13px]">
                      <Link href={`/projects/${projectId}/workflows/${r.id}`} className="font-mono text-xs hover:text-accent">{r.workflow_type}@{r.workflow_version}</Link>
                      <StatusBadge status={r.status} />
                      <span className="ml-auto text-xs text-subtle">{relativeTime(r.created_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </QueryState>
          </Panel>
          <Panel title="Project activity" bodyClassName="p-0" actions={<Link href={`/projects/${projectId}/activity`} className="text-xs text-accent">All</Link>}>
            <QueryState query={audit} isEmpty={(d) => d.length === 0} compact>
              {(logs) => (
                <ul className="divide-y divide-border">
                  {logs.slice(0, 6).map((l) => (
                    <li key={l.id} className="flex items-center gap-3 px-4 py-2 text-[13px]">
                      <span className="font-mono text-xs text-accent">{l.action}</span>
                      <span className="truncate text-muted">{humanize(l.resource_type)}</span>
                      <span className="ml-auto text-xs text-subtle">{relativeTime(l.created_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </QueryState>
          </Panel>
          <ConfirmDialog
            open={archiving}
            onClose={() => setArchiving(false)}
            title={`Archive ${p.name}?`}
            confirmLabel="Archive project"
            tone="danger"
            onConfirm={async () => {
              const updated = await platform.archiveProject(projectId);
              client.setQueryData(["project", projectId], updated);
              await client.invalidateQueries({ queryKey: ["projects"] });
            }}
          >
            <p>Archiving hides the project from the default project list. The backend keeps all its data, runs, approvals and audit history; nothing is deleted.</p>
            <p className="text-muted">Only owners and admins can archive; the backend checks your role.</p>
          </ConfirmDialog>
        </div>
      )}
    </QueryState>
  );
}

function LifecycleItem({ href, label, state, status }: { href: string; label: string; state: string; status?: string }) {
  return (
    <li>
      <Link href={href} className="flex items-center justify-between gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 hover:border-border-strong">
        <span className="min-w-0">
          <span className="block text-[13px] font-medium">{label}</span>
          <span className="block truncate text-xs text-muted">{state}</span>
        </span>
        {status && <StatusBadge status={status} />}
      </Link>
    </li>
  );
}
