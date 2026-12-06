"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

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
      <QueryState query={query}>
        {(r) => {
          const categories = Array.from(new Set(r.checks.map((c) => c.category)));
          const checks = r.checks.filter((c) => !category || c.category === category);
          return (
            <>
              <Notice tone={r.critical_blockers.length ? "danger" : "warning"} title={r.statement}>
                {r.critical_blockers.length > 0 && <>Critical blockers: {r.critical_blockers.join(", ")}. </>}
                There is deliberately no overall percentage. Evaluated {formatDateTime(r.evaluated_at)} ({r.environment}).
              </Notice>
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
                    <li key={c.id} className="px-4 py-3 text-[13px]">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={c.status} label={c.status.replace("_", " ")} />
                        <span className="font-medium">{c.title}</span>
                        <Badge tone={c.severity === "critical" ? "danger" : c.severity === "high" ? "warning" : "neutral"}>{c.severity}</Badge>
                        <Badge>{VERIFICATION[c.verification] ?? c.verification}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted">{c.explanation}</p>
                      <p className="mt-1 text-xs"><span className="text-subtle">Evidence:</span> {c.evidence}</p>
                      {c.remediation && <p className="mt-1 text-xs"><span className="text-subtle">Remediation:</span> {c.remediation}</p>}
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
