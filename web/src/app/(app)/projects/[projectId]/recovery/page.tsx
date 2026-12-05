"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { DataTable } from "@/components/ui/data";
import { Checkbox, Field, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, LoadingBlock, QueryState } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { quality, recovery } from "@/lib/api/endpoints";
import { formatDateTime, humanize, relativeTime } from "@/lib/format";

export default function RecoveryPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const cases = useQuery({
    queryKey: ["recovery-cases", projectId],
    queryFn: ({ signal }) => recovery.cases(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((c) => ["CREATED", "ANALYZING", "DIAGNOSED", "APPLYING", "APPLIED", "VERIFYING"].includes(c.state)) ? 4000 : 30_000),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Recovery Engine" description="Evidence-based diagnosis, minimal hash-bound patches, explicit approval, sandboxed application and independent Quality Guardian verification." />
      <NewCase projectId={projectId} />
      <Panel title="Recovery cases" bodyClassName="p-0">
        <QueryState query={cases} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No recovery cases" description="Open a case from a quality run whose gate did not pass." />}>
          {(d) => (
            <DataTable caption="Recovery cases" rows={d.items} rowKey={(c) => c.id} rowHref={(c) => `/projects/${projectId}/recovery/${c.id}`} pageSize={20}
              columns={[
                { key: "d", header: "Case", cell: (c) => <span className="line-clamp-1">{c.description}</span> },
                { key: "s", header: "State", cell: (c) => <StatusBadge status={c.state} /> },
                { key: "o", header: "Outcome", cell: (c) => (c.outcome ? <StatusBadge status={c.outcome} /> : <span className="text-xs text-subtle">—</span>) },
                { key: "c", header: "Category", cell: (c) => <Badge>{humanize(c.category)}</Badge>, hideBelow: "md" },
                { key: "w", header: "Opened", cell: (c) => <span className="text-xs text-muted">{relativeTime(c.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
    </div>
  );
}

function NewCase({ projectId }: { projectId: string }) {
  const search = useSearchParams();
  const router = useRouter();
  const client = useQueryClient();
  const [runId, setRunId] = useState(search.get("quality_run") ?? "");
  const [chosen, setChosen] = useState<string[]>([]);
  const runs = useQuery({ queryKey: ["quality-runs", projectId, "completed"], queryFn: ({ signal }) => quality.runs(projectId, { status: "completed", limit: 50 }, signal) });
  const findings = useQuery({ queryKey: ["quality-findings", projectId, runId, "for-recovery"], queryFn: ({ signal }) => quality.findings(projectId, runId, { limit: 100 }, signal), enabled: Boolean(runId) });
  const create = useMutation({
    mutationFn: () => recovery.fromQuality(projectId, { quality_run_id: runId, finding_ids: chosen }),
    onSuccess: async (c) => {
      await client.invalidateQueries({ queryKey: ["recovery-cases", projectId] });
      router.push(`/projects/${projectId}/recovery/${c.id}`);
    },
  });
  const failing = (runs.data?.items ?? []).filter((r) => r.gate_outcome && r.gate_outcome !== "PASS");
  return (
    <Panel title="Open a recovery case" description="Choose a completed quality run that did not pass and the findings to repair.">
      {runs.isPending ? <LoadingBlock rows={2} /> : failing.length === 0 ? <p className="text-xs text-muted">No completed quality runs with a non-passing gate.</p> : (
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <div className="max-w-md"><Field label="Quality run">{(p) => (
            <Select {...p} value={runId} onChange={(e) => { setRunId(e.target.value); setChosen([]); }}>
              <option value="">Select a run</option>
              {failing.map((r) => <option key={r.id} value={r.id}>{r.gate_outcome} · {r.profile.id} · {formatDateTime(r.created_at)}</option>)}
            </Select>
          )}</Field></div>
          {runId && (findings.isPending ? <LoadingBlock rows={2} /> : (
            <fieldset className="space-y-1">
              <legend className="mb-1 text-xs font-medium">Findings to target</legend>
              {(findings.data?.items ?? []).length === 0 && <p className="text-xs text-muted">This run has no findings.</p>}
              {(findings.data?.items ?? []).map((f) => (
                <Checkbox key={f.id} checked={chosen.includes(f.id)} onChange={(e) => setChosen((c) => (e.target.checked ? [...c, f.id] : c.filter((x) => x !== f.id)))}
                  label={<span><StatusBadge status={f.severity} label={f.severity} /> {f.title} <span className="font-mono text-xs text-muted">{f.path}{f.line_start ? `:${f.line_start}` : ""}</span></span>} />
              ))}
            </fieldset>
          ))}
          {create.error && <Notice tone="danger" title="The case was not opened">{(create.error as ApiError).detail}</Notice>}
          <Button type="submit" variant="primary" disabled={!runId || chosen.length === 0 || create.isPending}>Open case</Button>
        </form>
      )}
    </Panel>
  );
}
