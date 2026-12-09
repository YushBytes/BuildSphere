"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { AgentLauncher } from "@/components/agent-launcher";

import { DataTable } from "@/components/ui/data";
import { PageHeader } from "@/components/ui/page";
import { Badge, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { agents } from "@/lib/api/endpoints";
import { formatCost, formatNumber, relativeTime } from "@/lib/format";

export default function AgentsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const catalog = useQuery({ queryKey: ["agents-catalog"], queryFn: ({ signal }) => agents.catalog(signal), staleTime: 300_000 });
  const executions = useQuery({
    queryKey: ["agent-executions", projectId],
    queryFn: ({ signal }) => agents.executions(projectId, signal),
    refetchInterval: (q) => (q.state.data?.items.some((e) => ["queued", "running", "awaiting_approval"].includes(e.status)) ? 3000 : 30_000),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Agents" description="Bounded, metered agents that analyse and propose. They act only through declared tools; they never approve, deploy or change state on their own." />
      <Notice tone="info">Agent outputs are model-generated proposals. Deterministic validation and people decide what happens next; no agent has approval authority.</Notice>
      <Panel title="Start an agent" description="Choose a purpose and the project's recorded evidence">
        <QueryState query={catalog}>{c => <AgentLauncher projectId={projectId} catalog={c.items} />}</QueryState>
      </Panel>
      <Panel title="Executions" bodyClassName="p-0">
        <QueryState query={executions} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No agent executions in this project" description="Agents run as part of workflows (for example recovery diagnosis) or on request through the API." />}>
          {(d) => (
            <DataTable caption="Agent executions" rows={d.items} rowKey={(e) => e.execution_id} rowHref={(e) => `/projects/${projectId}/agents/${e.execution_id}`}
              columns={[
                { key: "agent", header: "Agent", cell: (e) => <span className="font-mono text-xs">{e.agent_id}@{e.agent_version}</span> },
                { key: "status", header: "Status", cell: (e) => <StatusBadge status={e.status} /> },
                { key: "steps", header: "Steps", cell: (e) => <span className="tabular text-xs">{e.steps_used}</span>, hideBelow: "sm" },
                { key: "tokens", header: "Tokens", cell: (e) => <span className="tabular text-xs">{formatNumber(e.usage.tokens)}</span>, hideBelow: "md" },
                { key: "cost", header: "Cost", cell: (e) => <span className="tabular text-xs">{formatCost(e.usage.cost_micros, e.usage.cost_micros > 0)}</span>, hideBelow: "lg" },
                { key: "when", header: "Started", cell: (e) => <span className="text-xs text-muted">{relativeTime(e.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <Panel title="Available agents" description="Registered definitions with their permissions and limits" bodyClassName="p-0">
        <QueryState query={catalog}>
          {(c) => (
            <DataTable caption="Agent catalog" rows={c.items} rowKey={(a) => `${a.agent_id}@${a.version}`}
              columns={[
                { key: "id", header: "Agent", cell: (a) => <span className="font-mono text-xs">{a.agent_id}@{a.version}</span> },
                { key: "desc", header: "Purpose", cell: (a) => <span className="text-xs text-muted">{a.description}</span>, hideBelow: "md" },
                { key: "perm", header: "Permissions", cell: (a) => <div className="flex flex-wrap gap-1">{a.permissions.map((p) => <Badge key={p}>{p}</Badge>)}</div> },
                { key: "limits", header: "Limits", cell: (a) => <span className="text-xs text-muted">{a.max_steps} steps · {formatNumber(a.max_total_tokens)} tokens · {a.timeout_seconds}s</span>, hideBelow: "lg" },
              ]} />
          )}
        </QueryState>
      </Panel>
    </div>
  );
}
