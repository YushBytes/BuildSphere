"use client";

import { ProjectEntry } from "@/components/workspace/project-entry";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Pencil } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Button, Hash, KeyValue, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { intelligence, platform, quality, runs } from "@/lib/api/endpoints";
import { formatDateTime, humanize, relativeTime } from "@/lib/format";
import { useProject } from "@/lib/hooks";
import { ProjectJourney } from "@/components/project-journey";
import { DecisionJournal } from "@/components/decision-journal";
import { ProjectTimeline } from "@/components/project-timeline";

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
          <header className="flex flex-wrap items-end justify-between gap-5 border-b border-border pb-5 pt-4 sm:pt-8">
            <div className="min-w-0">
              <StatusBadge status={p.is_archived ? "archived" : p.status} />
              <h1 className="mt-3 wrap-anywhere text-[clamp(2.25rem,5.5vw,5rem)] leading-none font-medium tracking-[-.065em]">{p.name}</h1>
              {p.description && <p className="mt-4 max-w-[65ch] text-base text-muted">{p.description}</p>}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => { setName(p.name); setDescription(p.description ?? ""); setEditing(true); }}>
                <Pencil className="size-3.5" aria-hidden /> Edit
              </Button>
              {isAdmin && !p.is_archived && (
                <Button variant="danger" onClick={() => setArchiving(true)}><Archive className="size-3.5" aria-hidden /> Archive</Button>
              )}
            </div>
          </header>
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
          <ProjectEntry projectId={projectId}/>
          <ProjectJourney projectId={projectId}/>
          <ProjectTimeline projectId={projectId} audit={audit} runs={latestRuns}/>
          <details className="rounded-lg border border-border bg-surface px-5">
            <summary className="cursor-pointer py-4 font-medium">Project details and decisions</summary>
            <div className="space-y-5 pb-5">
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
              </ul>
            </Panel>
          </div>
            </div>
          </details>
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
