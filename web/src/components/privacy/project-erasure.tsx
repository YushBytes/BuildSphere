"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useRole, useWorkspace } from "@/components/providers";
import { request } from "@/lib/api/client";
import { platform } from "@/lib/api/endpoints";

type Inventory = {
  direct_record_counts: Record<string, number>;
  active_or_unclean_work: Record<string, number>;
  missing_schema_tables: string[];
  external_storage: string[];
  retention: string[];
};
type Receipt = { id: string; target_project_id: string; stage: "fenced" | "database-erased" | "completed" };
const stages = { fenced: "Access fenced. Awaiting private maintenance", "database-erased": "Database erased. Workspace removal pending", completed: "Active project data erased" };

export function ProjectErasureSection() {
  const { current } = useWorkspace();
  const { role } = useRole();
  return current && role === "owner" ? <OwnerPrivacy key={current.organization.id} organization={current.organization.id} /> : null;
}

function OwnerPrivacy({ organization }: { organization: string }) {
  const cache = useQueryClient();
  const [project, setProject] = useState("");
  const [typed, setTyped] = useState("");
  const [retention, setRetention] = useState(false);
  const projects = useQuery({ queryKey: ["erasure-projects", organization], queryFn: ({signal}) => platform.projects(organization, true, signal) });
  const history = useQuery({ queryKey: ["erasure-history", organization], refetchInterval: 5000, queryFn: ({signal}) =>
    request<{ items: Receipt[] }>(`/platform/organizations/${organization}/project-erasures`, {signal}) });
  const recorded = history.data?.items.find(item => item.target_project_id === project);
  const inventory = useQuery({ queryKey: ["erasure-inventory", organization, project], enabled: !!project && !recorded,
    queryFn: ({signal}) => request<Inventory>(`/platform/projects/${project}/erasure-inventory`, {signal, retries: 0}) });
  const confirm = useMutation({ mutationFn: () => request<Receipt>(`/platform/projects/${project}/erasure`, {
    method: "POST", body: { target_project_id: typed, acknowledge_retention: retention },
  }), onSuccess: (record) => {
    cache.setQueryData<{ items: Receipt[] }>(["erasure-history", organization], old =>
      ({ items: [record, ...(old?.items ?? []).filter(item => item.id !== record.id)] }));
    setTyped(""); setRetention(false);
  } });
  const archived = (projects.data ?? []).filter(item => item.is_archived);
  const active = Object.entries(inventory.data?.active_or_unclean_work ?? {}).filter(([, count]) => count > 0);
  const storedRecords = Object.entries(inventory.data?.direct_record_counts ?? {}).filter(([, count]) => count > 0);
  const eligible = !!inventory.data && !active.length && !inventory.data.missing_schema_tables.length;
  return <section aria-labelledby="privacy-title" className="rounded-lg border border-border bg-surface-1 p-5 sm:p-8">
    <header className="mb-6 border-b border-border pb-4"><h2 id="privacy-title" className="text-2xl font-semibold tracking-tight">Project privacy</h2>
      <p className="mt-2 text-sm text-muted">Inspect archived project data, confirm permanent erasure, and track the maintenance receipt.</p></header>
    <div className="grid gap-8 lg:grid-cols-2">
      <div className="min-w-0 space-y-4"><h3 className="font-semibold">Erasure request</h3>
        <label className="grid gap-2 text-sm">Archived project
          <select aria-label="Archived project" className="min-h-11 rounded border border-border bg-surface-2 px-3" value={project} disabled={confirm.isPending} onChange={event => {setProject(event.target.value); setTyped(""); setRetention(false); confirm.reset();}}>
            <option value="">Choose a project</option>{archived.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
        {projects.isError && <p role="alert">Archived projects could not be loaded.</p>}
        {!archived.length && projects.isSuccess && <p className="text-sm text-muted">Archive a project to prepare it for erasure.</p>}
        {inventory.isFetching && <p role="status">Checking the project inventory…</p>}
        {inventory.isError && !recorded && <p role="alert">The project inventory is unavailable.</p>}
        {inventory.data && !recorded && <>
          <section aria-label="Erasure inventory" className="rounded-lg border border-border bg-surface-2 p-4">
            <details>
              <summary className="min-h-11 cursor-pointer py-2 font-medium">Inspect data inventory</summary>
              {storedRecords.length ? <dl className="divide-y divide-border">
                {storedRecords.map(([name,count]) => <div key={name} className="grid grid-cols-[minmax(0,1fr)_auto] gap-3 py-2 text-sm">
                  <dt className="break-words">{name.replaceAll("_", " ")}</dt><dd className="tabular-nums">{count.toLocaleString()}</dd>
                </div>)}
              </dl> : <p className="py-2 text-sm text-muted">No directly attributed database rows were counted.</p>}
            </details>
            <p className="text-sm text-muted">Workspace storage, managed secret values and runtime resources are checked during maintenance.</p>
          </section>
          {active.length > 0 && <p role="status">Stop or complete active work first. {active.map(([name,count]) => `${name}: ${count}`).join(", ")}</p>}
          {inventory.data.missing_schema_tables.length > 0 && <p role="alert">The backend schema is incomplete. Erasure is blocked.</p>}
          <button type="button" className="min-h-11 underline" onClick={() => void inventory.refetch()}>Refresh inventory</button>
          {eligible && <form className="space-y-4" onSubmit={event => {event.preventDefault(); if (typed === project && retention) confirm.mutate();}}>
            <p className="break-all text-sm">Confirm project ID <code>{project}</code>. Confirmation blocks access to the project. An operator must complete erasure during private maintenance.</p>
            <label className="grid gap-2 text-sm">Type the exact project ID<input autoComplete="off" className="min-h-11 rounded border border-border bg-surface-2 px-3" value={typed} onChange={event => setTyped(event.target.value)} /></label>
            <label className="flex items-start gap-2 text-sm"><input className="mt-1" type="checkbox" checked={retention} onChange={event => setRetention(event.target.checked)} />I acknowledge that audit records and authorized backups follow separate retention policies.</label>
            <button className="min-h-11 rounded border border-border px-4 disabled:opacity-50" disabled={confirm.isPending || typed !== project || !retention}>Confirm permanent erasure</button>
          </form>}
          {confirm.isError && <p role="alert">{confirm.error.message}</p>}
        </>}
      </div>
      <div className="min-w-0 space-y-4"><h3 className="font-semibold">Erasure receipts</h3>
        <p className="text-sm text-muted">If maintenance is interrupted, the operator can resume the same receipt. The state shows the last recorded step.</p>
        {history.isError && <p role="alert">Erasure receipts could not be refreshed.</p>}
        {history.isSuccess && !history.data.items.length && <p className="text-sm text-muted">No requests recorded for this workspace.</p>}
        <ol className="divide-y divide-border" aria-label="Erasure receipts" aria-live="polite">
          {history.data?.items.map(item => <li key={item.id} className="space-y-1 py-3"><p>{stages[item.stage]}</p><p className="break-all text-xs text-muted">Project {item.target_project_id}</p><p className="break-all text-xs text-muted">Receipt {item.id}</p></li>)}
        </ol>
      </div>
    </div>
  </section>;
}
