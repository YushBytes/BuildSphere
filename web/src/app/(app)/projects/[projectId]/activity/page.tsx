"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { AuditTable } from "@/components/audit/audit-table";
import { PageHeader } from "@/components/ui/page";
import { Panel } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { platform } from "@/lib/api/endpoints";

export default function ProjectActivityPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const logs = useQuery({ queryKey: ["project-audit", projectId], queryFn: ({ signal }) => platform.projectAudit(projectId, signal) });
  return (
    <div className="space-y-4">
      <PageHeader title="Project activity" description="The audit history of this project, as recorded by the backend. It cannot be edited." />
      <Panel bodyClassName="p-0">
        <QueryState query={logs} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No activity recorded" />}>
          {(d) => <AuditTable logs={d} />}
        </QueryState>
      </Panel>
    </div>
  );
}
