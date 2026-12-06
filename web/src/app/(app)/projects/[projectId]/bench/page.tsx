"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { DataTable } from "@/components/ui/data";
import { Field, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { bench, type BenchRun } from "@/lib/api/bench";
import { formatDateTime, relativeTime } from "@/lib/format";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${Math.round(v * 1000) / 10}%`);

export default function BenchPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const client = useQueryClient();
  const { isAdmin: canStart } = useRole();
  const overview = useQuery({ queryKey: ["bench-overview", projectId], queryFn: ({ signal }) => bench.overview(projectId, signal) });
  const suites = useQuery({ queryKey: ["bench-suites"], queryFn: ({ signal }) => bench.suites(signal) });
  const runs = useQuery({
    queryKey: ["bench-runs", projectId],
    queryFn: ({ signal }) => bench.runs(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((r) => ["queued", "running"].includes(r.status)) ? 3000 : false),
  });
  const [suite, setSuite] = useState("core@1.0.0");
  const [mode, setMode] = useState<"scripted" | "configured">("scripted");
  const [label, setLabel] = useState("");
  const [baseline, setBaseline] = useState("");
  const [candidate, setCandidate] = useState("");
  const start = useMutation({
    mutationFn: () => {
      const [suite_key = "", suite_version = ""] = suite.split("@");
      return bench.start(projectId, { suite_key, suite_version, provider_mode: mode, label: label.trim() || undefined }, crypto.randomUUID());
    },
    onSuccess: (run) => {
      void client.invalidateQueries({ queryKey: ["bench-runs", projectId] });
      router.push(`/projects/${projectId}/bench/${run.id}`);
    },
  });
  const completed = (runs.data?.items ?? []).filter((r) => r.status === "completed");
  return (
    <div className="space-y-4">
      <PageHeader title="BuildSphere Bench" description="Reproducible evaluation of BuildSphere's engineering systems on versioned datasets. Every number below comes from a stored run; nothing is estimated." />
      <QueryState query={overview} compact>
        {(o) => (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Panel title="Suites"><p className="text-2xl font-semibold tabular">{o.suites}</p></Panel>
            <Panel title="Runs"><p className="text-2xl font-semibold tabular">{o.runs}</p>
              <p className="text-xs text-muted">{Object.entries(o.runs_by_status).filter(([, n]) => n).map(([s, n]) => `${n} ${s}`).join(" · ") || "none yet"}</p></Panel>
            <Panel title="Latest task success">
              <p className="text-2xl font-semibold tabular">{pct(o.latest_completed?.totals.summary?.task_success_rate)}</p>
              {o.latest_completed && <p className="text-xs text-muted">{o.latest_completed.suite} · {o.latest_completed.provider_mode}</p>}
            </Panel>
            <Panel title="Latest safety pass rate">
              <p className="text-2xl font-semibold tabular">{pct(o.latest_completed?.totals.pillars?.safety)}</p>
              {o.latest_completed && <p className="text-xs text-muted">overall score {o.latest_completed.totals.overall ?? "—"}</p>}
            </Panel>
          </div>
        )}
      </QueryState>
      <Notice tone="info" title="Provider modes">
        <strong>Scripted</strong> replays reference responses stored in the dataset for AI-generated artifacts: it checks the scoring pipeline and
        reproducibility, not model quality. <strong>Configured</strong> calls this deployment&apos;s LLM provider (metered against your budgets).
        Every other task runs the real BuildSphere component deterministically in both modes.
      </Notice>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Suites" className="lg:col-span-2" bodyClassName="p-0">
          <QueryState query={suites} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No suites" />}>
            {(d) => (
              <DataTable caption="Benchmark suites" rows={d.items} rowKey={(s) => `${s.key}@${s.version}`}
                columns={[
                  { key: "name", header: "Suite", cell: (s) => <span className="font-medium">{s.name} <span className="font-mono text-xs text-muted">{s.key}@{s.version}</span></span> },
                  { key: "tasks", header: "Tasks", cell: (s) => <span className="tabular">{s.task_count}</span> },
                  { key: "dataset", header: "Dataset", cell: (s) => <span className="text-xs">v{s.dataset_version} <Hash value={s.dataset_sha256} label="dataset hash" /></span>, hideBelow: "md" },
                  { key: "eval", header: "Evaluator", cell: (s) => <span className="font-mono text-xs">{s.evaluator_version}</span>, hideBelow: "lg" },
                  { key: "status", header: "Status", cell: (s) => <StatusBadge status={s.status} /> },
                ]} />
            )}
          </QueryState>
        </Panel>
        <Panel title="Start a run" description={canStart ? "Runs execute in Boom with bounded time and budget." : "Owners and admins can start runs."}>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
            <Field label="Suite">{(p) => (
              <Select {...p} value={suite} onChange={(e) => setSuite(e.target.value)}>
                {(suites.data?.items ?? []).map((s) => <option key={`${s.key}@${s.version}`} value={`${s.key}@${s.version}`}>{s.name} {s.version}</option>)}
              </Select>)}</Field>
            <Field label="Provider mode">{(p) => (
              <Select {...p} value={mode} onChange={(e) => setMode(e.target.value as "scripted" | "configured")}>
                <option value="scripted">Scripted (reference responses)</option>
                <option value="configured">Configured LLM provider</option>
              </Select>)}</Field>
            <Field label="Label" hint="Optional, e.g. a build or prompt version.">{(p) => <Input {...p} value={label} maxLength={120} onChange={(e) => setLabel(e.target.value)} />}</Field>
            {start.error && <Notice tone="danger" title="Not started">{(start.error as ApiError).detail}</Notice>}
            <Button type="submit" variant="primary" disabled={!canStart || start.isPending}><FlaskConical className="size-3.5" aria-hidden /> Start run</Button>
          </form>
        </Panel>
      </div>
      <Panel title="Runs" bodyClassName="p-0">
        <QueryState query={runs} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No runs yet" description="Start a run to measure this build." />}>
          {(d) => (
            <DataTable caption="Bench runs" rows={d.items} rowKey={(r) => r.id} rowHref={(r) => `/projects/${projectId}/bench/${r.id}`}
              columns={[
                { key: "label", header: "Run", cell: (r: BenchRun) => <span className="text-xs"><span className="font-mono">{r.id.slice(0, 8)}</span> {r.label && <span className="text-muted">· {r.label}</span>}</span> },
                { key: "status", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                { key: "mode", header: "Mode", cell: (r) => <Badge tone={r.provider_mode === "scripted" ? "incomplete" : "accent"}>{r.provider_mode}</Badge> },
                { key: "success", header: "Success", cell: (r) => <span className="tabular text-xs">{r.totals.summary ? `${r.totals.summary.passed}/${r.totals.summary.tasks_selected}` : `${r.progress.finished}/${r.progress.selected}`}</span> },
                { key: "commit", header: "Commit", cell: (r) => <span className="font-mono text-xs">{r.buildsphere_commit.slice(0, 8)}</span>, hideBelow: "lg" },
                { key: "created", header: "Started", cell: (r) => <span className="text-xs text-muted" title={formatDateTime(r.created_at)}>{relativeTime(r.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <Panel title="Compare runs" description="Only runs on the same suite version, dataset, evaluator, scoring and task set are compared.">
        {completed.length < 2 ? <p className="text-xs text-muted">Two completed runs are needed.</p> : (
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Baseline">{(p) => <Select {...p} value={baseline} onChange={(e) => setBaseline(e.target.value)}><option value="">Choose…</option>{completed.map((r) => <option key={r.id} value={r.id}>{r.id.slice(0, 8)} {r.label ?? ""}</option>)}</Select>}</Field>
            <Field label="Candidate">{(p) => <Select {...p} value={candidate} onChange={(e) => setCandidate(e.target.value)}><option value="">Choose…</option>{completed.map((r) => <option key={r.id} value={r.id}>{r.id.slice(0, 8)} {r.label ?? ""}</option>)}</Select>}</Field>
            {baseline && candidate && baseline !== candidate && (
              <Link className="text-sm text-accent" href={`/projects/${projectId}/bench/compare?baseline=${baseline}&candidate=${candidate}`}>Compare</Link>
            )}
          </div>
        )}
      </Panel>
    </div>
  );
}
