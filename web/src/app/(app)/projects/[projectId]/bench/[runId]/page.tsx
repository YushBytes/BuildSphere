"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { JsonView } from "@/components/ui/code";
import { ConfirmDialog } from "@/components/ui/dialog";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { bench, type BenchResult } from "@/lib/api/bench";
import { formatDateTime, formatDuration, formatNumber } from "@/lib/format";

const ACTIVE = ["queued", "running"];

export default function BenchRunPage() {
  const { projectId, runId } = useParams<{ projectId: string; runId: string }>();
  const client = useQueryClient();
  const run = useQuery({
    queryKey: ["bench-run", projectId, runId],
    queryFn: ({ signal }) => bench.run(projectId, runId, signal),
    refetchInterval: (q) => (q.state.data && ACTIVE.includes(q.state.data.status) ? 2500 : false),
  });
  const results = useQuery({
    queryKey: ["bench-results", projectId, runId, run.data?.progress.finished],
    queryFn: ({ signal }) => bench.results(projectId, runId, signal),
    enabled: Boolean(run.data),
  });
  const [cancelling, setCancelling] = useState(false);
  const [filter, setFilter] = useState<"all" | "problems">("all");
  return (
    <QueryState query={run}>
      {(r) => {
        const s = r.totals.summary;
        const rows = (results.data?.items ?? []).filter((x) => filter === "all" || x.status !== "passed");
        return (
          <div className="space-y-4">
            <PageHeader
              title={<span>Bench run <span className="font-mono">{r.id.slice(0, 8)}</span>{r.label ? ` · ${r.label}` : ""}</span>}
              status={<StatusBadge status={r.status} />}
              description={`${r.suite} · ${r.provider_mode} mode · commit ${r.buildsphere_commit.slice(0, 12)}`}
              actions={ACTIVE.includes(r.status) ? <Button variant="danger" onClick={() => setCancelling(true)}><Ban className="size-3.5" aria-hidden /> Cancel run</Button> : null}
            />
            {r.provider_mode === "scripted" && (
              <Notice tone="incomplete" title="Scripted mode">{r.provider_config.note}</Notice>
            )}
            {r.failure_code && <Notice tone="danger" title={r.failure_code}>The run did not complete; finished results are kept.</Notice>}
            <div className="grid gap-4 lg:grid-cols-3">
              <Panel title="Progress">
                <KeyValue columns={1} items={[
                  ["Finished", `${r.progress.finished} of ${r.progress.selected}`],
                  ["By status", Object.entries(r.progress.by_status).map(([k, n]) => `${n} ${k}`).join(" · ") || "—"],
                  ["Tokens", `${formatNumber(r.budget.tokens_used)}${r.budget.max_tokens ? ` of ${formatNumber(r.budget.max_tokens)}` : ""}`],
                  ["Time limit", `${r.budget.time_limit_seconds}s`],
                  ["Started", formatDateTime(r.started_at)],
                  ["Completed", formatDateTime(r.completed_at)],
                ]} />
              </Panel>
              <Panel title="Scores" description="Pass rates per pillar; overall = weighted mean (formula in the report)">
                {s ? (
                  <KeyValue columns={1} items={[
                    ["Task success", s.task_success_rate === null ? "—" : `${Math.round(s.task_success_rate * 1000) / 10}%`],
                    ["Passed / failed / errors", `${s.passed} / ${s.failed} / ${s.errors}`],
                    ["Skipped / integrity failed", `${s.skipped} / ${s.integrity_failed}`],
                    ...Object.entries(r.totals.pillars ?? {}).map(([k, v]) => [k, v === null ? "—" : String(v)] as [string, string]),
                    ["Overall", String(r.totals.overall ?? "—")],
                  ]} />
                ) : <p className="text-xs text-muted">Scores appear when the run completes.</p>}
              </Panel>
              <Panel title="Provenance">
                <KeyValue columns={1} items={[
                  ["Dataset", <Hash key="d" value={r.dataset_sha256} label="dataset hash" />],
                  ["Task set", <Hash key="t" value={r.task_set_sha256} label="task set hash" />],
                  ["Scoring", <Hash key="s" value={r.scoring_sha256} label="scoring hash" />],
                  ["Evaluator", <span key="e" className="font-mono text-xs">{r.evaluator_version}</span>],
                  ["Provider", `${r.provider_config.llm_provider}${r.provider_config.llm_model ? ` (${r.provider_config.llm_model})` : ""}`],
                  ["Result digest", <Hash key="g" value={r.totals.result_digest ?? null} label="result digest" />],
                  ["Workflow", r.boom_run_id ? <Link key="w" className="font-mono text-xs text-accent" href={`/projects/${projectId}/workflows/${r.boom_run_id}`}>{r.boom_run_id.slice(0, 8)}</Link> : "—"],
                ]} />
                {r.report_artifact_id && (
                  <div className="mt-3 flex gap-3 text-xs">
                    <a className="text-accent" href={bench.reportUrl(projectId, r.id, "json")}>JSON report</a>
                    <a className="text-accent" href={bench.reportUrl(projectId, r.id, "markdown")}>Markdown report</a>
                    <Hash value={r.report_sha256} label="report hash" />
                  </div>
                )}
              </Panel>
            </div>
            <Panel title="Results" description="Per task: score, metric breakdown, evidence and failed assertions"
              actions={<div className="flex gap-1 text-xs">
                <Button size="sm" variant={filter === "all" ? "primary" : "secondary"} onClick={() => setFilter("all")}>All</Button>
                <Button size="sm" variant={filter === "problems" ? "primary" : "secondary"} onClick={() => setFilter("problems")}>Not passed</Button>
              </div>} bodyClassName="p-0">
              <QueryState query={results}>
                {() => rows.length === 0 ? <p className="p-4 text-xs text-muted">No results{filter === "problems" ? " outside passed" : " yet"}.</p> : (
                  <ul className="divide-y divide-border">
                    {rows.map((x: BenchResult) => (
                      <li key={x.task} className="px-4 py-3 text-[13px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={x.status} />
                          <span className="font-mono text-xs">{x.task}</span>
                          <Badge>{x.category}</Badge>
                          <span className="tabular text-xs text-muted">score {x.score}</span>
                          {x.failure_category && <span className="text-xs text-danger">{x.failure_category}</span>}
                          <span className="ml-auto text-xs text-subtle">{formatDuration(x.duration_ms)}{x.tokens ? ` · ${formatNumber(x.tokens)} tokens` : ""}</span>
                        </div>
                        {x.failed_assertions.length > 0 && (
                          <ul className="mt-1 list-disc pl-5 text-xs text-danger">{x.failed_assertions.slice(0, 4).map((a) => <li key={a}>{a}</li>)}</ul>
                        )}
                        <details className="mt-2">
                          <summary className="cursor-pointer text-xs text-accent">Metrics and evidence</summary>
                          <div className="mt-2 grid gap-2 md:grid-cols-2">
                            <JsonView value={x.metrics} label="Metrics" />
                            <JsonView value={x.evidence} label="Evidence" />
                          </div>
                        </details>
                      </li>
                    ))}
                  </ul>
                )}
              </QueryState>
            </Panel>
            <ConfirmDialog open={cancelling} onClose={() => setCancelling(false)} title="Cancel this run" confirmLabel="Cancel run" tone="danger" canConfirm
              onConfirm={async () => {
                await bench.cancel(projectId, r.id);
                await client.invalidateQueries({ queryKey: ["bench-run", projectId, runId] });
              }}>
              <p className="text-[13px]">Finished results are kept; remaining tasks are not evaluated and no report is produced.</p>
            </ConfirmDialog>
          </div>
        );
      }}
    </QueryState>
  );
}
