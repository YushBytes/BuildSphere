"use client";

import { useQuery } from "@tanstack/react-query";

import { AuditTable } from "@/components/audit/audit-table";
import { useWorkspace } from "@/components/providers";
import { PageHeader } from "@/components/ui/page";
import { Panel } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { platform } from "@/lib/api/endpoints";
import { useProjects } from "@/lib/hooks";

export default function ActivityPage() {
  const { current } = useWorkspace();
  const projects = useProjects(true);
  const logs = useQuery({
    queryKey: ["org-audit", current?.organization.id],
    queryFn: ({ signal }) => platform.organizationAudit(current?.organization.id as string, signal),
    enabled: Boolean(current),
  });
  const names = new Map((projects.data ?? []).map((p) => [p.id, p.name]));
  return (
    <div className="space-y-4">
      <PageHeader title="Activity" description={`Audit history of ${current?.organization.name ?? "this workspace"}: who did what, to which resource, and when. Records are read-only.`} />
      <Panel bodyClassName="p-0">
        <QueryState query={logs} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No activity recorded" />}>
          {(d) => <AuditTable logs={d} projectNames={names} />}
        </QueryState>
      </Panel>
    </div>
  );
}
