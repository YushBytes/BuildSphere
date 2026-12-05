"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { JsonView } from "@/components/ui/code";
import { DataTable } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { delivery } from "@/lib/api/endpoints";
import { formatDateTime, relativeTime } from "@/lib/format";

export default function ReleasesPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const client = useQueryClient();
  const { isAdmin } = useRole();
  const releases = useQuery({
    queryKey: ["releases", projectId],
    queryFn: ({ signal }) => delivery.releases(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((r) => ["draft", "building"].includes(r.state)) ? 4000 : 30_000),
  });
  const [selectedId, setSelectedId] = useState<string | null>(search.get("release"));
  const selected = releases.data?.items.find((r) => r.id === selectedId) ?? releases.data?.items[0];
  const provenance = useQuery({ queryKey: ["provenance", projectId, selected?.id], queryFn: ({ signal }) => delivery.provenance(projectId, selected?.id as string, signal), enabled: Boolean(selected?.provenance_artifact_id) });
  const [approving, setApproving] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  return (
    <div className="space-y-4">
      <PageHeader title="Releases" description="Deterministic release identities built in the Assembly Sandbox, with hash-verified artifacts and provenance." />
      <Panel title="Release history" bodyClassName="p-0">
        <QueryState query={releases} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No releases" description="Create a release from a pushed delivery case." />}>
          {(d) => (
            <DataTable caption="Releases" rows={d.items} rowKey={(r) => r.id} pageSize={20}
              columns={[
                { key: "v", header: "Version", cell: (r) => <button type="button" onClick={() => setSelectedId(r.id)} className="font-mono text-xs hover:text-accent">{r.version}</button> },
                { key: "s", header: "State", cell: (r) => <StatusBadge status={r.state} /> },
                { key: "c", header: "Source commit", cell: (r) => <Hash value={r.commit_sha} label="commit" />, hideBelow: "sm" },
                { key: "a", header: "Artifact", cell: (r) => <Hash value={r.artifact_sha256} label="artifact hash" />, hideBelow: "md" },
                { key: "w", header: "Created", cell: (r) => <span className="text-xs text-muted">{relativeTime(r.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      {selected && (
        <Panel
          title={`Release ${selected.version}`}
          actions={
            <>
              <StatusBadge status={selected.state} />
              {selected.artifact_id && <a href={`/api/bs/v1/projects/${projectId}/delivery/releases/${selected.id}/artifact`} className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-surface-2 px-2 text-xs hover:bg-surface-3"><Download className="size-3" aria-hidden /> Artifact</a>}
              {selected.state === "ready" && <Button size="sm" variant="primary" disabled={!isAdmin} onClick={() => { setConfirmed(false); setApproving(true); }}>Approve release</Button>}
            </>
          }
        >
          {selected.failure_code && <Notice tone="danger" title={selected.failure_code} className="mb-3">The build or verification did not succeed.</Notice>}
          <KeyValue columns={3} items={[
            ["Identity", <Hash key="i" value={selected.identity} label="release identity" />],
            ["Source commit", <Hash key="c" value={selected.commit_sha} label="commit" />],
            ["Verified revision", <Hash key="r" value={selected.revision_sha256} label="revision" />],
            ["Artifact SHA-256", <Hash key="a" value={selected.artifact_sha256} label="artifact hash" />],
            ["Quality evidence", <Link key="q" href={`/projects/${projectId}/quality/${selected.quality_run_id}`} className="font-mono text-xs text-accent">{selected.quality_run_id.slice(0, 8)}</Link>],
            ["Delivery case", <Link key="d" href={`/projects/${projectId}/delivery/${selected.case_id}`} className="font-mono text-xs text-accent">{selected.case_id.slice(0, 8)}</Link>],
            ["Approved", selected.approved_at ? `${formatDateTime(selected.approved_at)}` : "not approved (required for production)"],
          ]} />
          <details className="mt-3"><summary className="cursor-pointer text-xs text-accent">Release notes</summary><pre className="mt-1 whitespace-pre-wrap rounded border border-border bg-code p-2 font-mono text-xs">{selected.notes}</pre></details>
          {selected.provenance_artifact_id && (
            <div className="mt-3">
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-subtle">Provenance</h3>
              <QueryState query={provenance} compact>{(p) => <JsonView value={p} label="Provenance" />}</QueryState>
            </div>
          )}
        </Panel>
      )}
      <ConfirmDialog
        open={approving}
        onClose={() => setApproving(false)}
        title={`Approve release ${selected?.version ?? ""}`}
        confirmLabel="Approve release"
        canConfirm={confirmed}
        onConfirm={async () => {
          if (!selected?.artifact_sha256) return;
          await delivery.approveRelease(projectId, selected.id, { artifact_sha256: selected.artifact_sha256 });
          await client.invalidateQueries({ queryKey: ["releases", projectId] });
        }}
      >
        <p>Approving binds to the exact artifact hash below. An approved release is required before any production deployment.</p>
        <p className="font-mono text-xs break-all">{selected?.artifact_sha256}</p>
        <Checkbox label="I reviewed the release, its source commit, quality evidence and provenance." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
      </ConfirmDialog>
    </div>
  );
}
