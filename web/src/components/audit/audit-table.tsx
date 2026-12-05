"use client";

import { useMemo, useState } from "react";

import { DataTable } from "@/components/ui/data";
import { Input, Select } from "@/components/ui/form";
import { Hash } from "@/components/ui/primitives";
import { EmptyState } from "@/components/ui/states";
import type { AuditLog } from "@/lib/api/types";
import { formatDateTime, humanize } from "@/lib/format";

/** Metadata keys never shown even if present (defence in depth; the backend already refuses forbidden keys). */
const HIDDEN = /secret|token|password|credential|api[_-]?key|authorization/i;

export function summarizeMetadata(metadata: Record<string, unknown>): string {
  return Object.entries(metadata)
    .filter(([k]) => !HIDDEN.test(k))
    .slice(0, 4)
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ")
    .slice(0, 240);
}

/** Read-only audit history with client-side filtering and paging (the audit endpoints return complete lists). */
export function AuditTable({ logs, projectNames }: { logs: AuditLog[]; projectNames?: Map<string, string> }) {
  const [action, setAction] = useState("");
  const [resource, setResource] = useState("");
  const resources = useMemo(() => [...new Set(logs.map((l) => l.resource_type))].sort(), [logs]);
  const filtered = useMemo(() => logs.filter((l) => (!action || l.action.includes(action.trim())) && (!resource || l.resource_type === resource)), [logs, action, resource]);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3 border-b border-border px-3 py-2.5 text-xs text-muted">
        <label className="flex items-center gap-2">Action <Input value={action} onChange={(e) => setAction(e.target.value)} placeholder="e.g. delivery.case" className="w-52" /></label>
        <label className="flex items-center gap-2">Resource
          <Select value={resource} onChange={(e) => setResource(e.target.value)} className="w-48">
            <option value="">All</option>
            {resources.map((r) => <option key={r} value={r}>{humanize(r)}</option>)}
          </Select>
        </label>
        <span className="ml-auto tabular">{filtered.length} of {logs.length} records</span>
      </div>
      <DataTable caption="Audit history" rows={filtered} rowKey={(l) => l.id} pageSize={50} empty={<EmptyState title="No matching records" />}
        columns={[
          { key: "w", header: "When", cell: (l) => <span className="whitespace-nowrap text-xs text-muted">{formatDateTime(l.created_at)}</span> },
          { key: "a", header: "Action", cell: (l) => <span className="font-mono text-xs text-accent">{l.action}</span> },
          { key: "r", header: "Resource", cell: (l) => <span className="text-xs">{humanize(l.resource_type)} <Hash value={l.resource_id} length={8} label="resource id" /></span> },
          { key: "u", header: "Actor", cell: (l) => (l.user_id ? <Hash value={l.user_id} length={8} label="user id" /> : <span className="text-xs text-muted">system</span>), hideBelow: "sm" },
          { key: "p", header: "Project", cell: (l) => <span className="text-xs">{l.project_id ? (projectNames?.get(l.project_id) ?? l.project_id.slice(0, 8)) : "—"}</span>, hideBelow: "lg" },
          { key: "m", header: "Details", cell: (l) => <span className="text-xs text-muted">{summarizeMetadata(l.metadata)}</span>, hideBelow: "md" },
        ]} />
    </div>
  );
}
