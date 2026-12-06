"use client";

import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";

import { PageHeader } from "@/components/ui/page";
import { Badge, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { LoadingBlock, QueryState } from "@/components/ui/states";
import { bench } from "@/lib/api/bench";

export default function ComparePage() {
  return (
    <Suspense fallback={<LoadingBlock rows={3} />}>
      <Compare />
    </Suspense>
  );
}

const delta = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${v}`);

function Compare() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const baseline = search.get("baseline") ?? "";
  const candidate = search.get("candidate") ?? "";
  const cmp = useQuery({
    queryKey: ["bench-compare", projectId, baseline, candidate],
    queryFn: ({ signal }) => bench.compare(projectId, baseline, candidate, signal),
    enabled: Boolean(baseline && candidate),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Compare Bench runs" description="Baseline versus candidate on the same suite version, dataset, evaluator, scoring and task set." />
      {!baseline || !candidate ? <Notice tone="warning" title="Choose two runs">Pick a baseline and a candidate on the Bench page.</Notice> : (
        <QueryState query={cmp}>
          {(c) => (
            <div className="space-y-4">
              <Panel title="Runs">
                <KeyValue items={[
                  ["Baseline", `${c.baseline.id.slice(0, 8)} ${c.baseline.label ?? ""} · ${c.baseline.provider_mode} · ${c.baseline.buildsphere_commit.slice(0, 8)}`],
                  ["Candidate", `${c.candidate.id.slice(0, 8)} ${c.candidate.label ?? ""} · ${c.candidate.provider_mode} · ${c.candidate.buildsphere_commit.slice(0, 8)}`],
                ]} />
              </Panel>
              {!c.compatible ? (
                <Notice tone="warning" title="These runs cannot be compared">
                  {c.reasons.join("; ")}. {c.note}
                </Notice>
              ) : (
                <>
                  <div className="grid gap-4 lg:grid-cols-3">
                    <Panel title="Change">
                      <KeyValue columns={1} items={[
                        ["Overall", delta(c.overall_delta)],
                        ...Object.entries(c.pillar_delta ?? {}).map(([k, v]) => [k, delta(v)] as [string, string]),
                        ["Reproducible", c.reproducible ? "identical result digest" : "results differ"],
                      ]} />
                    </Panel>
                    <Panel title="Efficiency">
                      <KeyValue columns={1} items={[
                        ["Duration", `${c.efficiency?.baseline.duration_ms ?? 0} ms → ${c.efficiency?.candidate.duration_ms ?? 0} ms`],
                        ["Tokens", `${c.efficiency?.baseline.tokens ?? 0} → ${c.efficiency?.candidate.tokens ?? 0}`],
                      ]} />
                    </Panel>
                    <Panel title="Configuration changes">
                      {Object.keys(c.configuration_changes ?? {}).length === 0 ? <p className="text-xs text-muted">None.</p> : (
                        <KeyValue columns={1} items={Object.entries(c.configuration_changes ?? {}).map(([k, [a, b]]) => [k, `${String(a)} → ${String(b)}`] as [string, string])} />
                      )}
                    </Panel>
                  </div>
                  {(c.safety_regressions ?? []).length > 0 && (
                    <Notice tone="danger" title={`${c.safety_regressions?.length} safety regression(s)`}>
                      {c.safety_regressions?.map((r) => r.task).join(", ")}
                    </Notice>
                  )}
                  <Panel title={`Regressions (${c.regressions?.length ?? 0})`}>
                    {(c.regressions ?? []).length === 0 ? <p className="text-xs text-muted">No task went from passed to anything else.</p> : (
                      <ul className="space-y-2">{c.regressions?.map((r) => (
                        <li key={r.task} className="text-[13px]">
                          <span className="font-mono text-xs">{r.task}</span> <Badge>{r.category}</Badge> {r.pillar && <Badge tone={r.pillar === "safety" ? "danger" : "neutral"}>{r.pillar}</Badge>}{" "}
                          <StatusBadge status={r.from} /> → <StatusBadge status={r.to} />
                          {r.failed_assertions.length > 0 && <p className="text-xs text-danger">{r.failed_assertions.join("; ")}</p>}
                        </li>))}
                      </ul>
                    )}
                  </Panel>
                  <Panel title={`Improvements (${c.improvements?.length ?? 0})`}>
                    {(c.improvements ?? []).length === 0 ? <p className="text-xs text-muted">None.</p> : (
                      <ul className="space-y-1 text-[13px]">{c.improvements?.map((r) => <li key={r.task}><span className="font-mono text-xs">{r.task}</span> {r.from} → {r.to}</li>)}</ul>
                    )}
                  </Panel>
                </>
              )}
            </div>
          )}
        </QueryState>
      )}
    </div>
  );
}
