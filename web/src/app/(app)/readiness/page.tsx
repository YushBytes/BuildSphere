"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { flushSync } from "react-dom";
import Link from "next/link";

import { Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { readiness, type ReadinessCheck } from "@/lib/api/bench";
import { formatDateTime } from "@/lib/format";

const VERIFICATION: Record<string, string> = {
  operationally_tested: "Operationally tested",
  externally_configured: "Configured, not yet exercised",
  locally_verified: "Checked by the server now",
  ci_verified: "Proven by CI (not this deployment)",
  not_verified: "Not verified",
};

export default function ReadinessPage() {
  const query = useQuery({ queryKey: ["readiness"], queryFn: ({ signal }) => readiness.get(signal) });
  const [category, setCategory] = useState("");
  return (
    <div className="space-y-4">
      <PageHeader title="Production readiness" description="Each check inspects this deployment's actual configuration and recorded evidence. A setting being present is never reported as a working integration." />
      <Link href="/settings#privacy-title" className="inline-flex min-h-11 items-center text-accent underline">Review project privacy and erasure receipts</Link>
      <QueryState query={query}>
        {(r) => {
          const categories = Array.from(new Set(r.checks.map((c) => c.category)));
          const checks = r.checks.filter((c) => !category || c.category === category);
          return (
            <>
              <section className="space-y-3 rounded-xl border border-border bg-surface p-4 sm:p-6" aria-label="Release decision">
                <Notice tone={r.critical_blockers.length ? "danger" : "warning"} title={r.statement}>
                  Evaluated {formatDateTime(r.evaluated_at)} ({r.environment}).
                </Notice>
                {r.critical_blockers.length > 0 && <>
                  <h2 className="font-semibold">Critical blockers</h2>
                  <ul className="divide-y divide-border">
                    {r.critical_blockers.map(id => <li key={id}>
                      <a href={`#release-check-${id}`} className="flex min-h-11 items-center text-sm text-accent underline" onClick={() => {
                        if (category) flushSync(() => setCategory(""));
                      }}>
                        {r.checks.find(check => check.id === id)?.title ?? id}
                      </a>
                    </li>)}
                  </ul>
                </>}
              </section>
              <div className="flex flex-wrap gap-2 text-xs">
                {Object.entries(r.summary).filter(([, n]) => n > 0).map(([s, n]) => <span key={s} className="flex items-center gap-1"><StatusBadge status={s} /> {n}</span>)}
              </div>
              <Panel bodyClassName="p-0" actions={
                <label className="flex items-center gap-2 text-xs text-muted">Category
                  <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-40">
                    <option value="">All</option>{categories.map((c) => <option key={c} value={c}>{c}</option>)}
                  </Select>
                </label>} title="Checks">
                <ul className="divide-y divide-border">
                  {checks.map((c: ReadinessCheck) => (
                    <li key={c.id} id={`release-check-${c.id}`} tabIndex={-1} className="scroll-mt-32 px-4 py-3 text-[13px] target:bg-accent-bg">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={c.status} label={c.status.replace("_", " ")} />
                        <span className="font-medium">{c.title}</span>
                        <Badge tone={c.severity === "critical" ? "danger" : c.severity === "high" ? "warning" : "neutral"}>{c.severity}</Badge>
                        <Badge>{VERIFICATION[c.verification] ?? c.verification}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted">{c.explanation}</p>
                      <p className="mt-1 text-xs"><span className="text-subtle">Evidence:</span> {c.evidence}</p>
                      {c.remediation && <p className="mt-1 text-xs"><span className="text-subtle">Remediation:</span> {c.remediation}</p>}
                      {c.id.startsWith("release.") && c.status !== "PASS" && <details className="mt-3">
                        <summary className="min-h-11 cursor-pointer text-accent">Prepare verification handoff</summary>
                        <label className="grid gap-2 text-xs">External coding-agent brief
                          <textarea readOnly rows={5} className="w-full rounded border border-border bg-surface-2 p-2" value={[
                            `Release gate ${c.id}: ${c.title}. Current status: ${c.status}.`,
                            c.remediation,
                            "Propose a minimal reviewable change with targeted verification and sanitized evidence.",
                            "Keep access boundaries and existing release gates. Do not deploy or execute destructive actions.",
                            "Record configuration, results and remaining blockers separately.",
                          ].join("\n")} />
                        </label>
                      </details>}
                    </li>
                  ))}
                </ul>
              </Panel>
            </>
          );
        }}
      </QueryState>
    </div>
  );
}
