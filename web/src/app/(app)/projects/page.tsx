"use client";

import { FolderPlus, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { useWorkspace } from "@/components/providers";
import { DataTable } from "@/components/ui/data";
import { Checkbox, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { ButtonLink, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { formatDateTime, relativeTime } from "@/lib/format";
import { useProjects } from "@/lib/hooks";

export default function ProjectsPage() {
  const { current } = useWorkspace();
  const [archived, setArchived] = useState(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const projects = useProjects(archived);
  const statuses = useMemo(() => [...new Set((projects.data ?? []).map((p) => p.status))].sort(), [projects.data]);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (projects.data ?? []).filter((p) => (!q || p.name.toLowerCase().includes(q) || (p.description ?? "").toLowerCase().includes(q) || p.slug.includes(q)) && (!status || p.status === status));
  }, [projects.data, search, status]);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Projects"
        description={`Projects in ${current?.organization.name ?? "this workspace"}.`}
        actions={<ButtonLink href="/projects/new" variant="primary"><FolderPlus className="size-4" aria-hidden /> New project</ButtonLink>}
      />
      <Panel bodyClassName="p-0">
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-3 py-2.5">
          <label className="relative flex-1 min-w-[200px]">
            <span className="sr-only">Search projects</span>
            <Search className="absolute left-2 top-2 size-4 text-subtle" aria-hidden />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by name or description" className="pl-8" />
          </label>
          <label className="flex items-center gap-2 text-xs text-muted">
            Status
            <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-36">
              <option value="">All</option>
              {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </label>
          <Checkbox label="Include archived" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
        </div>
        <QueryState query={projects} isEmpty={(d) => d.length === 0} empty={
          <EmptyState title="No projects yet" description="Create a project to start with an idea or a repository." action={<ButtonLink href="/projects/new" variant="primary">New project</ButtonLink>} />
        }>
          {() => (
            <DataTable
              caption="Projects"
              rows={filtered}
              rowKey={(p) => p.id}
              rowHref={(p) => `/projects/${p.id}`}
              pageSize={25}
              empty={<EmptyState title="No projects match these filters" />}
              columns={[
                { key: "name", header: "Name", cell: (p) => p.name },
                { key: "description", header: "Description", cell: (p) => <span className="line-clamp-1 text-muted">{p.description || "—"}</span>, hideBelow: "md" },
                { key: "status", header: "Status", cell: (p) => <StatusBadge status={p.is_archived ? "archived" : p.status} /> },
                { key: "updated", header: "Updated", cell: (p) => <span className="text-xs text-muted" title={formatDateTime(p.updated_at)}>{relativeTime(p.updated_at)}</span>, hideBelow: "sm" },
              ]}
            />
          )}
        </QueryState>
      </Panel>
    </div>
  );
}
