"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Play, Radio } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useRole } from "@/components/providers";
import { WorkflowFlow } from "@/components/workflow-flow";
import { JsonView } from "@/components/ui/code";
import { DataTable } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { artifacts, runs } from "@/lib/api/endpoints";
import type { TaskSummary } from "@/lib/api/types";
import { type RunEvent, subscribeRunEvents } from "@/lib/api/sse";
import { formatDateTime, formatDuration, relativeTime } from "@/lib/format";
import { TERMINAL_RUN } from "@/lib/status";

type Live = "connecting" | "live" | "ended" | "unavailable";

const OWNER_LABEL: Record<string, string> = { copilot: "Project Copilot", bench: "Bench", sandbox: "Assembly Sandbox", quality: "Quality Guardian", recovery: "Recovery Engine", delivery: "Delivery" };
const OWNER_PAGE: Record<string, string> = { copilot: "code", bench: "bench", sandbox: "sandbox", quality: "quality", recovery: "recovery", delivery: "delivery" };

export default function RunDetailPage() {
  const { projectId, runId } = useParams<{ projectId: string; runId: string }>();
  const client = useQueryClient();
  const { isAdmin, role } = useRole();
  const run = useQuery({
    queryKey: ["run", projectId, runId],
    queryFn: ({ signal }) => runs.get(projectId, runId, signal),
    refetchInterval: (q) => (q.state.data && !TERMINAL_RUN.has(q.state.data.status) ? 3000 : false),
  });
  // Stream state is keyed by run id, so switching runs never shows another run's events.
  const [stream, setStream] = useState<{ runId: string; events: RunEvent[]; live: Live }>({ runId, events: [], live: "connecting" });
  const events = stream.runId === runId ? stream.events : [];
  const live: Live = stream.runId === runId ? stream.live : "connecting";
  const [task, setTask] = useState<TaskSummary | null>(null);
  const [action, setAction] = useState<"cancel" | "resume" | null>(null);

  useEffect(() => {
    const update = (fn: (s: { events: RunEvent[]; live: Live }) => { events: RunEvent[]; live: Live }) =>
      setStream((prev) => ({ runId, ...fn(prev.runId === runId ? prev : { events: [], live: "connecting" }) }));
    return subscribeRunEvents(
      projectId,
      runId,
      (e) => {
        update((s) => ({ events: [...s.events, e].slice(-300), live: "live" }));
        if (/^(TASK_|RUN_)/.test(e.type)) void client.invalidateQueries({ queryKey: ["run", projectId, runId] });
      },
      () => update((s) => ({ ...s, live: "ended" })),
      () => update((s) => ({ ...s, live: "unavailable" })),
    );
  }, [projectId, runId, client]);

  const taskDetail = useQuery({ queryKey: ["task", projectId, runId, task?.id, run.data?.tasks.find(t => t.id === task?.id)?.status], queryFn: ({ signal }) => runs.task(projectId, runId, task?.id as string, signal), enabled: Boolean(task),
    refetchInterval: () => run.data && !TERMINAL_RUN.has(run.data.status) ? 3000 : false });
  const reportTask=run.data?.workflow_type === "project_review" ? run.data.tasks.find(t => t.key === "report" && t.status === "succeeded") : undefined;
  const review=useQuery({queryKey:["review-report",projectId,runId,reportTask?.id],enabled:Boolean(reportTask),queryFn:({signal}) => runs.task(projectId,runId,reportTask!.id,signal)});

  return (
    <QueryState query={run}>
      {(r) => {
        const terminal = TERMINAL_RUN.has(r.status);
        const waiting = r.tasks.filter((t) => t.status === "waiting_approval");
        return (
          <div className="space-y-4">
            <PageHeader
              title={<span className="font-mono">{r.workflow_type}@{r.workflow_version}</span>}
              status={<StatusBadge status={r.status} />}
              description={`Run ${r.id} · created ${relativeTime(r.created_at)}`}
              actions={
                <>
                  {!terminal && !r.managed_by && <Button variant="danger" onClick={() => setAction("cancel")}><Ban className="size-3.5" aria-hidden /> Cancel run</Button>}
                  {r.status === "failed" && !r.managed_by && <Button onClick={() => setAction("resume")}><Play className="size-3.5" aria-hidden /> Resume</Button>}
                </>
              }
            />
            {r.managed_by && (
              <Notice tone="info" title={`Managed by ${OWNER_LABEL[r.managed_by] ?? r.managed_by}`}>
                This run carries {OWNER_LABEL[r.managed_by] ?? r.managed_by} state, so it is cancelled from that system&apos;s own page (which also
                updates its case or job and applies its own permissions). The generic run controls are not offered.
                {OWNER_PAGE[r.managed_by] && <> <a className="text-accent" href={`/projects/${projectId}/${OWNER_PAGE[r.managed_by]}`}>Open {OWNER_LABEL[r.managed_by]}</a></>}
              </Notice>
            )}
            {r.cancel_requested_at && !terminal && <Notice tone="warning" title="Cancellation requested">Running tasks stop cooperatively at their next checkpoint.</Notice>}
            {waiting.length > 0 && <Notice tone="warning" title="Suspended for approval">{waiting.map((t) => t.key).join(", ")} {waiting.length === 1 ? "is" : "are"} waiting for a person; no worker is held while waiting.</Notice>}
            {r.error_code && <Notice tone="danger" title={r.error_code}>{r.error_message}</Notice>}
            {reportTask && <Panel title="Review report" description="Deterministic evidence for the exact analysis and selected checks">
              <QueryState query={review}>{data => {
                const report=data.result?.report;
                if(!report || typeof report !== "object" || Array.isArray(report)) return <Notice tone="warning">The report result is unavailable. Inspect the task evidence below.</Notice>;
                const document=report as Record<string,unknown>;
                const evidence=document.evidence && typeof document.evidence === "object" ? document.evidence as Record<string,unknown> : {};
                return <div className="space-y-3">
                  <p className="text-sm">Analysis <span className="font-mono">{String(document.analysis_id)}</span> · snapshot <span className="font-mono">{String(document.snapshot_id)}</span></p>
                  <div className="grid gap-3 lg:grid-cols-3">{Object.entries(evidence).map(([name,result]) => <div key={name} className="min-w-0 space-y-2"><h3 className="text-sm font-semibold">{name}</h3><JsonView value={result} label={`${name} review evidence`}/></div>)}</div>
                  {Array.isArray(document.limitations) && <ul className="space-y-1 text-xs text-muted">{document.limitations.map((line,i) => <li key={i}>{String(line)}</li>)}</ul>}
                  {typeof data.result?.artifact_id === "string" && <a className="inline-block text-sm text-accent underline" href={artifacts.contentUrl(projectId,data.result.artifact_id)} download="project-review.json">Download verified report</a>}
                </div>;
              }}</QueryState>
            </Panel>}
            <Panel title="Execution flow" description="Task dependencies and current status from the workflow runtime">
              <WorkflowFlow key={runId} run={r} onSelect={setTask} />
            </Panel>
            <div className="grid gap-4 xl:grid-cols-3">
              <Panel title="Run" className="xl:col-span-1">
                <KeyValue columns={1} items={[
                  ["Id", <Hash key="id" value={r.id} length={36} label="run id" />],
                  ["Started", formatDateTime(r.started_at)],
                  ["Completed", formatDateTime(r.completed_at)],
                  ["Duration", r.started_at && r.completed_at ? formatDuration(Date.parse(r.completed_at) - Date.parse(r.started_at)) : terminal ? "—" : "in progress"],
                  ["Tasks", `${r.tasks.filter((t) => t.status === "succeeded").length} of ${r.tasks.length} succeeded`],
                ]} />
              </Panel>
              <Panel title="Tasks" description="Select a task for attempts, timing and errors" className="xl:col-span-2" bodyClassName="p-0">
                <DataTable caption="Tasks" rows={r.tasks} rowKey={(t) => t.id}
                  columns={[
                    { key: "key", header: "Task", cell: (t) => <button type="button" onClick={() => setTask(t)} className="font-mono text-xs hover:text-accent">{t.key}</button> },
                    { key: "status", header: "Status", cell: (t) => <StatusBadge status={t.status} /> },
                    { key: "attempts", header: "Attempts", cell: (t) => <span className="tabular text-xs">{t.attempt_count}/{t.max_attempts}</span> },
                    { key: "retry", header: "Retry", cell: (t) => (t.next_attempt_at && !TERMINAL_RUN.has(t.status) ? <span className="text-xs text-warning">next {relativeTime(t.next_attempt_at)}</span> : "—"), hideBelow: "md" },
                    { key: "err", header: "Error", cell: (t) => <span className="text-xs text-danger">{t.error_code ?? ""}</span>, hideBelow: "sm" },
                  ]} />
              </Panel>
            </div>
            {task && (
              <Panel title={`Task ${task.key}`} actions={<Button size="sm" variant="ghost" onClick={() => setTask(null)}>Close</Button>}>
                <QueryState query={taskDetail}>
                  {(t) => (
                    <div className="space-y-3">
                      <KeyValue columns={3} items={[["Type", `${t.task_type}`], ["Status", <StatusBadge key="s" status={t.status} />], ["Deadline", formatDateTime(t.deadline_at)]]} />
                      {Array.isArray(t.attempts) && t.attempts.length > 0 && (
                        <DataTable caption="Attempts" rows={t.attempts} rowKey={(a) => String(a.attempt_number)}
                          columns={[
                            { key: "n", header: "#", cell: (a) => a.attempt_number },
                            { key: "s", header: "Status", cell: (a) => <StatusBadge status={a.status} /> },
                            { key: "w", header: "Worker", cell: (a) => <span className="font-mono text-xs">{a.worker_id}</span>, hideBelow: "sm" },
                            { key: "e", header: "Error", cell: (a) => <span className="text-xs text-danger">{a.error_code ? `${a.error_code}: ${a.error_message ?? ""}` : ""}</span> },
                          ]} />
                      )}
                      {t.result ? <JsonView value={t.result} label="Task result" /> : null}
                    </div>
                  )}
                </QueryState>
              </Panel>
            )}
            <Panel
              title="Event timeline"
              description="Latest 300 ordered events streamed from Boom. Reconnection resumes from the last event."
              actions={<Badge tone={live === "live" ? "success" : live === "ended" ? "neutral" : live === "unavailable" ? "danger" : "info"}><Radio className="size-3" aria-hidden /> {live === "live" ? "Live" : live === "ended" ? "Complete" : live === "unavailable" ? "Unavailable" : "Connecting"}</Badge>}
              bodyClassName="p-0"
            >
              {events.length === 0 ? <p className="px-4 py-6 text-center text-xs text-muted">{live === "unavailable" ? "The event stream could not be opened." : "Waiting for events…"}</p> : (
                <ol className="max-h-[420px] divide-y divide-border overflow-y-auto" aria-live="polite" tabIndex={0} aria-label="Workflow event history">
                  {events.map((e) => (
                    <li key={e.seq} className="flex items-baseline gap-3 px-4 py-1.5 text-xs">
                      <span className="tabular w-10 text-right text-subtle">{e.seq}</span>
                      <span className={`font-mono ${e.type.includes("FAIL") ? "text-danger" : e.type.includes("SUCCEEDED") || e.type.includes("COMPLETED") ? "text-success" : e.type.includes("APPROVAL") || e.type.includes("SUSPEND") ? "text-warning" : "text-fg"}`}>{e.type}</span>
                      <span className="min-w-0 flex-1 truncate font-mono text-muted">{JSON.stringify(e.data)}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>
            <ConfirmDialog
              open={action !== null}
              onClose={() => setAction(null)}
              title={action === "cancel" ? "Cancel this run?" : "Resume this run?"}
              confirmLabel={action === "cancel" ? "Cancel run" : "Resume run"}
              tone={action === "cancel" ? "danger" : "primary"}
              onConfirm={async () => {
                if (action === "cancel") await runs.cancel(projectId, runId);
                else await runs.resume(projectId, runId);
                await client.invalidateQueries({ queryKey: ["run", projectId, runId] });
              }}
            >
              {action === "cancel" ? (
                <>
                  <p>Queued tasks are cancelled immediately; running tasks are asked to stop and finish at their next checkpoint. Work already completed (and any external effects it had) is not undone.</p>
                  <p className="text-muted">Some workflows (for example delivery or recovery) have their own cancel actions that also update their case state; prefer those from the owning page.</p>
                </>
              ) : (
                <p>Failed tasks get a fresh attempt budget and the run continues from where it stopped. Completed tasks are not repeated.</p>
              )}
              <p className="text-xs text-subtle">Your workspace role: {role ?? "unknown"}{isAdmin ? "" : ". The backend decides whether you may do this."}</p>
            </ConfirmDialog>
          </div>
        );
      }}
    </QueryState>
  );
}
