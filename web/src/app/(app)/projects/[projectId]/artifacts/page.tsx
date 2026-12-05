"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { DataTable, Pager } from "@/components/ui/data";
import { PageHeader } from "@/components/ui/page";
import { Badge, Hash, Panel } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { artifacts } from "@/lib/api/endpoints";
import { formatBytes, relativeTime } from "@/lib/format";

const LIMIT = 50;

export default function ArtifactsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [offset, setOffset] = useState(0);
  const list = useQuery({ queryKey: ["artifacts", projectId, offset], queryFn: ({ signal }) => artifacts.list(projectId, { limit: LIMIT, offset }, signal) });
  return (
    <div className="space-y-4">
      <PageHeader title="Artifacts" description="Content-addressed outputs: reports, manifests, logs, patches, change sets, build archives and provenance. Every download is integrity-checked by the API." />
      <Panel bodyClassName="p-0">
        <QueryState query={list} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No artifacts yet" />}>
          {(d) => (
            <>
              <DataTable caption="Artifacts" rows={d.items} rowKey={(a) => a.id}
                columns={[
                  { key: "n", header: "Name", cell: (a) => <a className="font-mono text-xs text-accent" href={artifacts.contentUrl(projectId, a.id)}>{a.name}</a> },
                  { key: "t", header: "Type", cell: (a) => <Badge>{a.artifact_type}</Badge> },
                  { key: "s", header: "Size", cell: (a) => <span className="tabular text-xs">{formatBytes(a.size_bytes)}</span>, hideBelow: "sm" },
                  { key: "h", header: "SHA-256", cell: (a) => <Hash value={a.sha256} label="artifact hash" />, hideBelow: "md" },
                  { key: "w", header: "Created", cell: (a) => <span className="text-xs text-muted">{relativeTime(a.created_at)}</span>, hideBelow: "sm" },
                ]} />
              <Pager label="Artifacts" total={d.total} limit={d.limit} offset={d.offset} onChange={setOffset} />
            </>
          )}
        </QueryState>
      </Panel>
    </div>
  );
}
