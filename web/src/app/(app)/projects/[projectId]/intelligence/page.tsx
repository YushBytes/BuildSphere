"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { EngineeringPlan } from "@/components/intelligence/engineering-plan";
import { CodeBlock } from "@/components/ui/code";
import { TabPanel, Tabs } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, ErrorState, LoadingBlock, QueryState } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { intelligence, runs } from "@/lib/api/endpoints";
import type { BriefRun, Clarification, IdeaInput, Json } from "@/lib/api/types";
import { formatDateTime, humanize, relativeTime } from "@/lib/format";
import { STAGES, type StageId, stageState } from "@/lib/intelligence";
import { cn } from "@/lib/utils";

export default function IntelligencePage() {
  const { projectId } = useParams<{ projectId: string }>();
  const search = useSearchParams();
  const client = useQueryClient();
  const overview = useQuery({ queryKey: ["intelligence", projectId], queryFn: ({ signal }) => intelligence.overview(projectId, signal) });
  const [stage, setStage] = useState<StageId>("idea");
  const [startedRunId, setRunId] = useState<string | null>(search.get("run"));
  const recent = useQuery({
    queryKey: ["runs", projectId, "brief"],
    queryFn: ({ signal }) => runs.list(projectId, { limit: 20 }, signal),
    enabled: !startedRunId,
  });
  // The run shown: one started here (or linked), otherwise the project's latest Engineering Brief run.
  const runId = startedRunId ?? recent.data?.items.find((r) => r.workflow_type === "engineering_brief")?.id ?? null;
  const brief = useQuery({
    queryKey: ["brief-run", projectId, runId],
    queryFn: ({ signal }) => intelligence.briefRun(projectId, runId as string, signal),
    enabled: Boolean(runId),
    refetchInterval: (q) => (q.state.data && ["running", "queued", "pending"].includes(q.state.data.status) ? 2000 : false),
  });
  useEffect(() => {
    if (brief.data && !["running", "queued", "pending"].includes(brief.data.status)) void client.invalidateQueries({ queryKey: ["intelligence", projectId] });
  }, [brief.data, client, projectId]);
  const start = useMutation({
    mutationFn: () => intelligence.startBrief(projectId),
    onSuccess: (run) => {
      setRunId(run.id);
      setStage("brief");
    },
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="BuildSphere Intelligence"
        description="From an idea to an approved Engineering Brief. Generated content is labelled with its origin; nothing is approved automatically."
        actions={
          <Button variant="primary" onClick={() => start.mutate()} disabled={!overview.data?.idea_revision || start.isPending || brief.data?.status === "running"}>
            <Play className="size-3.5" aria-hidden /> {start.isPending ? "Starting…" : "Generate Engineering Brief"}
          </Button>
        }
      />
      {start.error && <Notice tone="danger" title="The brief run was not started">{(start.error as ApiError).detail}</Notice>}
      <QueryState query={overview}>
        {(o) => (
          <>
            <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8" aria-label="Brief stages">
              {STAGES.map((s, i) => {
                const st = stageState(s.id, o);
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => setStage(s.id)}
                      aria-current={stage === s.id ? "step" : undefined}
                      className={cn("w-full rounded-md border px-2.5 py-2 text-left transition-colors", stage === s.id ? "border-accent bg-accent-bg" : "border-border bg-surface hover:border-border-strong")}
                    >
                      <span className="block text-[11px] text-subtle">{i + 1}. {s.label}</span>
                      <span className="mt-1 block"><StatusBadge status={st.status} label={st.label} /></span>
                    </button>
                  </li>
                );
              })}
            </ol>
            {brief.data && <BriefRunPanel run={brief.data} projectId={projectId} />}
            {stage === "idea" && <IdeaStage projectId={projectId} />}
            {stage === "clarifications" && <ClarificationsStage projectId={projectId} />}
            {["requirements", "srs", "feasibility", "technology", "architecture"].includes(stage) && <ArtifactStage projectId={projectId} kind={stage} />}
            {stage === "brief" && <SpecificationStage projectId={projectId} run={brief.data} />}
            {stage === "brief" && (
              <EngineeringPlan
                projectId={projectId}
                approvedVersion={(() => {
                  const spec = o.artifacts.specification as { decision?: string | null; version?: number } | null | undefined;
                  return spec?.decision === "approved" && typeof spec.version === "number" ? spec.version : null;
                })()}
              />
            )}
          </>
        )}
      </QueryState>
    </div>
  );
}

function BriefRunPanel({ run, projectId }: { run: BriefRun; projectId: string }) {
  const waiting = run.approval === "waiting";
  return (
    <Panel
      title="Latest Engineering Brief run"
      description={`Started ${relativeTime(run.started_at ?? run.created_at)} · workflow ${run.workflow_type}@${run.workflow_version}`}
      actions={<StatusBadge status={run.status} />}
    >
      <div className="flex flex-wrap gap-1.5">
        {run.tasks.map((t) => <StatusBadge key={t.id} status={t.status} label={`${t.key}: ${humanize(t.status)}`} />)}
      </div>
      {run.error_code && <Notice tone="danger" title={run.error_code} className="mt-3">{run.error_message}</Notice>}
      {run.approval === "not_ready" && (
        <Notice tone="warning" className="mt-3" title="Not ready for approval">The specification is not ready for planning (for example, blocking questions are still open). Resolve them and generate again.</Notice>
      )}
      {waiting && <p className="mt-3 text-xs text-warning">The run is waiting for an approval of the specification snapshot below (stage 8).</p>}
      <p className="mt-2 text-[11px] text-subtle">Run <Hash value={run.id} length={8} label="run id" /> · <a className="text-accent" href={`/projects/${projectId}/workflows/${run.id}`}>Inspect in Workflows</a></p>
    </Panel>
  );
}

const LIST_FIELDS: (keyof IdeaInput)[] = ["target_users", "business_goals", "desired_features", "constraints", "preferred_technologies"];

function ideaToForm(c: IdeaInput | undefined): Record<string, string> {
  if (!c) return {};
  return {
    title: c.title, description: c.description, problem_statement: c.problem_statement ?? "", budget: c.budget ?? "", timeline: c.timeline ?? "",
    ...Object.fromEntries(LIST_FIELDS.map((k) => [k, ((c[k] as string[] | undefined) ?? []).join("\n")])),
  };
}

function IdeaStage({ projectId }: { projectId: string }) {
  const idea = useQuery({ queryKey: ["idea", projectId], queryFn: ({ signal }) => intelligence.idea(projectId, signal), retry: false });
  const noIdea = idea.error instanceof ApiError && idea.error.status === 404;
  if (idea.isPending) return <LoadingBlock />;
  if (idea.isError && !noIdea) return <ErrorState error={idea.error} onRetry={() => void idea.refetch()} />;
  // Remount the form when a new revision arrives, so it always starts from the saved idea.
  return <IdeaForm key={idea.data?.revision ?? "new"} projectId={projectId} revision={idea.data ?? null} />;
}

function IdeaForm({ projectId, revision }: { projectId: string; revision: { revision: number; created_at: string; content: IdeaInput } | null }) {
  const client = useQueryClient();
  const [form, setForm] = useState<Record<string, string>>(() => ideaToForm(revision?.content));
  const noIdea = revision === null;
  const save = useMutation({
    mutationFn: () => {
      const body: IdeaInput = { title: (form.title ?? "").trim(), description: (form.description ?? "").trim() };
      if (form.problem_statement?.trim()) body.problem_statement = form.problem_statement.trim();
      if (form.budget?.trim()) body.budget = form.budget.trim();
      if (form.timeline?.trim()) body.timeline = form.timeline.trim();
      for (const k of LIST_FIELDS) {
        const items = (form[k] ?? "").split("\n").map((x) => x.trim()).filter(Boolean);
        if (items.length) (body as unknown as Record<string, unknown>)[k] = items;
      }
      return intelligence.putIdea(projectId, body);
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["idea", projectId] });
      await client.invalidateQueries({ queryKey: ["intelligence", projectId] });
    },
  });
  const err = save.error instanceof ApiError ? save.error : null;
  const set = (k: string) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <Panel title="Idea" description={revision ? `Revision ${revision.revision} · ${formatDateTime(revision.created_at)}. Saving an unchanged idea does not create a revision.` : "Describe what you want to build."}>
      <form className="grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <div className="md:col-span-2"><Field label="Title" required>{(p) => <Input {...p} value={form.title ?? ""} onChange={set("title")} required maxLength={200} />}</Field></div>
        <div className="md:col-span-2"><Field label="Description" required>{(p) => <Textarea {...p} value={form.description ?? ""} onChange={set("description")} required rows={5} />}</Field></div>
        <div className="md:col-span-2"><Field label="Problem statement">{(p) => <Textarea {...p} value={form.problem_statement ?? ""} onChange={set("problem_statement")} rows={3} />}</Field></div>
        {LIST_FIELDS.map((k) => (
          <Field key={k} label={humanize(k)} hint="One per line">{(p) => <Textarea {...p} value={form[k] ?? ""} onChange={set(k)} rows={3} />}</Field>
        ))}
        <Field label="Budget">{(p) => <Input {...p} value={form.budget ?? ""} onChange={set("budget")} />}</Field>
        <Field label="Timeline">{(p) => <Input {...p} value={form.timeline ?? ""} onChange={set("timeline")} />}</Field>
        {err && <div className="md:col-span-2"><Notice tone="danger" title="The idea was not saved">{err.detail}</Notice></div>}
        {save.isSuccess && <p role="status" className="text-xs text-success md:col-span-2">Saved as revision {save.data.revision}.</p>}
        <div className="md:col-span-2"><Button type="submit" variant="primary" disabled={save.isPending || !form.title?.trim() || !form.description?.trim()}>{noIdea ? "Submit idea" : "Save idea"}</Button></div>
      </form>
    </Panel>
  );
}

function ClarificationsStage({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["clarifications", projectId], queryFn: ({ signal }) => intelligence.clarifications(projectId, undefined, signal) });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: ["clarifications", projectId] });
    await client.invalidateQueries({ queryKey: ["intelligence", projectId] });
  };
  const answer = useMutation({ mutationFn: (id: string) => intelligence.answer(projectId, [{ question_id: id, answer: (answers[id] ?? "").trim() }]), onSuccess: refresh });
  const dismiss = useMutation({ mutationFn: (q: Clarification) => intelligence.dismiss(projectId, q.id, { reason: "dismissed in the UI", assumption: (answers[q.id] ?? "").trim() || undefined }), onSuccess: refresh });
  return (
    <Panel title="Clarification questions" description="Open questions are never hidden. Blocking questions must be resolved before the brief can be approved.">
      <QueryState query={list} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No questions yet" description="Questions appear after requirements are generated." />}>
        {(items) => (
          <ul className="space-y-3">
            {items.map((q) => (
              <li key={q.id} className="rounded-md border border-border bg-surface-2 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[11px] text-subtle">{q.id}</span>
                  <StatusBadge status={q.status} />
                  {q.blocks_architecture && <Badge tone="danger">Blocks architecture</Badge>}
                  <Badge>{humanize(q.category)}</Badge>
                  <Badge tone={q.priority === "high" ? "danger" : q.priority === "medium" ? "warning" : "neutral"}>{q.priority} priority</Badge>
                  <span className="text-[11px] text-subtle">source: {q.source}</span>
                </div>
                <p className="mt-2 text-[13px] text-fg">{q.question}</p>
                <p className="mt-0.5 text-xs text-muted">Why: {q.reason}</p>
                {q.answers?.length ? <p className="mt-2 text-xs text-success">Answer: {q.answers[q.answers.length - 1]?.answer}</p> : null}
                {q.dismissal_reason && <p className="mt-2 text-xs text-muted">Dismissed: {q.dismissal_reason}</p>}
                {q.status === "open" && (
                  <div className="mt-2 space-y-2">
                    <Field label="Answer, or the assumption to record if dismissing">
                      {(p) => <Textarea {...p} rows={2} value={answers[q.id] ?? ""} onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))} />}
                    </Field>
                    <div className="flex gap-2">
                      <Button size="sm" variant="primary" disabled={!answers[q.id]?.trim() || answer.isPending} onClick={() => answer.mutate(q.id)}>Answer</Button>
                      <Button size="sm" disabled={dismiss.isPending} onClick={() => dismiss.mutate(q)}>Dismiss with assumption</Button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      {(answer.error || dismiss.error) && <Notice tone="danger" className="mt-3" title="The backend refused this">{((answer.error ?? dismiss.error) as ApiError).detail}</Notice>}
    </Panel>
  );
}

function Origin({ origin, provenance }: { origin?: string; provenance?: string | null }) {
  if (!origin) return null;
  const tone = origin === "explicit" ? "success" : origin === "inferred" ? "warning" : "info";
  return (
    <span className="inline-flex gap-1">
      <Badge tone={tone} title="Where this came from">{origin}</Badge>
      {provenance && provenance !== "not_applicable" && <Badge tone={provenance === "quote_verified" || provenance === "user_asserted" ? "success" : "danger"}>{humanize(provenance)}</Badge>}
    </span>
  );
}

function ArtifactStage({ projectId, kind }: { projectId: string; kind: string }) {
  const artifact = useQuery({ queryKey: ["intel-artifact", projectId, kind], queryFn: ({ signal }) => intelligence.artifact(projectId, kind, signal), retry: false });
  const srsMd = useQuery({
    queryKey: ["srs-md", projectId, artifact.data?.version],
    queryFn: ({ signal }) => intelligence.srsMarkdown(projectId, artifact.data?.version as number, signal),
    enabled: kind === "srs" && Boolean(artifact.data),
  });
  const notGenerated = artifact.error instanceof ApiError && artifact.error.status === 404;
  if (artifact.isPending) return <LoadingBlock />;
  if (notGenerated) return <Panel><EmptyState title={`${humanize(kind)} not generated yet`} description="Generate the Engineering Brief to create it." /></Panel>;
  if (artifact.isError) return <ErrorState error={artifact.error} onRetry={() => void artifact.refetch()} />;
  const a = artifact.data;
  const c = a.content as Json;
  return (
    <Panel
      title={`${humanize(kind)} v${a.version}`}
      description={`Generated by ${a.generated_by}${a.provider ? ` (${a.provider}/${a.model})` : ""} from idea revision ${a.idea_revision} · ${formatDateTime(a.created_at)}`}
      actions={<Hash value={a.content_sha256} label="content hash" />}
    >
      {a.generated_by === "llm" && <Notice tone="info" className="mb-3">Model-generated. Items are labelled explicit (stated by you), inferred or recommendation; inferred and recommended items are not facts.</Notice>}
      {kind === "requirements" && <RequirementsView content={c} />}
      {kind === "srs" && (srsMd.data ? <CodeBlock label="SRS markdown">{srsMd.data}</CodeBlock> : <LoadingBlock />)}
      {kind === "feasibility" && <FeasibilityView content={c} />}
      {kind === "technology" && <TechnologyView content={c} />}
      {kind === "architecture" && <ArchitectureView content={c} />}
    </Panel>
  );
}

type Row = Json & { id?: string; title?: string; name?: string; description?: string; origin?: string; provenance_check?: string | null; priority?: string; type?: string; source_excerpt?: string | null };

function RequirementsView({ content }: { content: Json }) {
  const [tab, setTab] = useState("requirements");
  const groups = ["requirements", "features", "user_stories", "user_roles", "assumptions", "risks", "dependencies"].filter((k) => Array.isArray(content[k]));
  return (
    <div>
      {typeof content.summary === "string" && <p className="mb-3 text-[13px] text-fg">{content.summary}</p>}
      <Tabs label="Requirement groups" value={tab} onChange={setTab} tabs={groups.map((g) => ({ id: g, label: humanize(g), count: (content[g] as unknown[]).length }))} />
      <TabPanel id={tab}>
        <ul className="space-y-2">
          {((content[tab] as Row[]) ?? []).map((r, i) => (
            <li key={r.id ?? i} className="rounded-md border border-border bg-surface-2 p-2.5">
              <div className="flex flex-wrap items-center gap-2">
                {r.id && <span className="font-mono text-[11px] text-subtle">{r.id}</span>}
                <span className="text-[13px] font-medium">{r.title ?? r.name ?? (r as Json).goal as string ?? (r as Json).statement as string ?? (r as Json).description as string}</span>
                {r.priority && <Badge>{r.priority}</Badge>}
                {r.type && <Badge>{humanize(r.type)}</Badge>}
                <Origin origin={r.origin} provenance={r.provenance_check} />
              </div>
              {r.description && r.description !== r.title && <p className="mt-1 text-xs text-muted">{r.description}</p>}
              {r.source_excerpt && <p className="mt-1 text-xs text-subtle">Source: “{r.source_excerpt}”</p>}
            </li>
          ))}
        </ul>
      </TabPanel>
    </div>
  );
}

function FeasibilityView({ content }: { content: Json }) {
  const dims = (content.dimensions as Row[] | undefined) ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <StatusBadge status={String(content.overall_assessment)} />
        <Badge>complexity: {String(content.complexity)}</Badge>
        {(content.effort_estimate as Json | null)?.range ? <Badge>effort: {String((content.effort_estimate as Json).range)} ({String((content.effort_estimate as Json).confidence)} confidence)</Badge> : null}
      </div>
      <p className="text-[13px]">{String(content.summary ?? "")}</p>
      <ul className="grid gap-2 md:grid-cols-2">
        {dims.map((d, i) => (
          <li key={i} className="rounded-md border border-border bg-surface-2 p-2.5">
            <div className="flex items-center gap-2"><span className="text-[13px] font-medium">{humanize(String(d.dimension))}</span><StatusBadge status={String(d.assessment)} /><Badge>basis: {String(d.basis)}</Badge></div>
            <p className="mt-1 text-xs text-muted">{String(d.rationale)}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TechnologyView({ content }: { content: Json }) {
  const recs = (content.recommendations as Row[] | undefined) ?? [];
  return (
    <div className="space-y-3">
      <p className="text-[13px]">{String(content.summary ?? "")}</p>
      <ul className="grid gap-2 md:grid-cols-2">
        {recs.map((r, i) => (
          <li key={i} className="rounded-md border border-border bg-surface-2 p-2.5">
            <div className="flex flex-wrap items-center gap-2"><Badge>{humanize(String(r.category))}</Badge><span className="text-[13px] font-medium">{String(r.technology)}</span><Badge tone={r.applicability === "required" ? "accent" : "neutral"}>{String(r.applicability)}</Badge></div>
            <p className="mt-1 text-xs text-muted">{String(r.rationale)}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ArchitectureView({ content }: { content: Json }) {
  const spec = (content.spec as Json | undefined) ?? content;
  const components = (spec.components as Row[] | undefined) ?? [];
  const decisions = (spec.decisions as Row[] | undefined) ?? [];
  return (
    <div className="space-y-4">
      <div className="flex gap-2"><Badge tone="accent">{humanize(String(spec.style ?? ""))}</Badge></div>
      <p className="text-[13px]">{String(spec.overview ?? "")}</p>
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Components</h3>
        <ul className="grid gap-2 md:grid-cols-2">
          {components.map((c) => (
            <li key={c.id} className="rounded-md border border-border bg-surface-2 p-2.5">
              <div className="flex items-center gap-2"><span className="font-mono text-[11px] text-subtle">{c.id}</span><span className="text-[13px] font-medium">{c.name}</span><Badge>{humanize(String(c.kind))}</Badge></div>
              <p className="mt-1 text-xs text-muted">{String(c.responsibility ?? "")}</p>
              {Array.isArray(c.depends_on) && c.depends_on.length > 0 && <p className="mt-1 text-[11px] text-subtle">Depends on: {(c.depends_on as string[]).join(", ")}</p>}
            </li>
          ))}
        </ul>
      </div>
      {decisions.length > 0 && (
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Decisions</h3>
          <ul className="space-y-2">
            {decisions.map((d) => (
              <li key={d.id} className="rounded-md border border-border bg-surface-2 p-2.5 text-xs">
                <p className="text-[13px] font-medium">{d.id}: {d.title}</p>
                <p className="mt-1 text-muted">{String(d.decision)} — {String(d.rationale)}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {typeof content.component_diagram_mermaid === "string" && (
        <details>
          <summary className="cursor-pointer text-xs text-accent">Component diagram source (Mermaid)</summary>
          <CodeBlock>{content.component_diagram_mermaid}</CodeBlock>
        </details>
      )}
    </div>
  );
}

function SpecificationStage({ projectId, run }: { projectId: string; run: BriefRun | undefined }) {
  const client = useQueryClient();
  const spec = useQuery({ queryKey: ["specification", projectId], queryFn: ({ signal }) => intelligence.artifact(projectId, "specification", signal), retry: false });
  const [open, setOpen] = useState<"approved" | "rejected" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [note, setNote] = useState("");
  const snapshot = run?.snapshot;
  const waiting = run?.approval === "waiting" && snapshot;
  const content = spec.data?.content as Json | undefined;
  const validation = (content?.validation ?? {}) as { status?: string; ready_for_planning?: boolean; errors?: Json[]; warnings?: Json[] };
  const unresolved = useMemo(() => (Array.isArray(content?.unresolved_questions) ? (content?.unresolved_questions as Json[]) : []), [content]);
  if (spec.isPending) return <LoadingBlock />;
  if (spec.error instanceof ApiError && spec.error.status === 404) return <Panel><EmptyState title="No Engineering Brief yet" description="Generate the Engineering Brief to assemble the specification." /></Panel>;
  if (spec.isError) return <ErrorState error={spec.error} />;
  return (
    <Panel
      title={`Engineering Brief (specification v${spec.data.version})`}
      description="The Boom execution contract: requirements, feasibility, technology and architecture bound by content hash."
      actions={<Hash value={spec.data.content_sha256} label="specification hash" />}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={validation.status} />
          <StatusBadge status={validation.ready_for_planning ? "ready" : "not_ready"} label={validation.ready_for_planning ? "Ready for planning" : "Not ready for planning"} />
          <Badge>contract {String(content?.contract ?? "")} {String(content?.schema_version ?? "")}</Badge>
        </div>
        {(validation.errors ?? []).map((e, i) => <Notice key={i} tone="danger" title={String(e.code)}>{String(e.message)}</Notice>)}
        {(validation.warnings ?? []).map((w, i) => <Notice key={i} tone="warning" title={String(w.code)}>{String(w.message)}</Notice>)}
        {unresolved.length > 0 && <Notice tone="warning" title={`${unresolved.length} unresolved question(s)`}>{unresolved.map((q) => String(q.question ?? q.id)).join(" · ")}</Notice>}
        <KeyValue items={[
          ["Artifacts", Array.isArray(content?.artifacts) ? (content?.artifacts as Json[]).map((a) => `${a.kind} v${a.version}`).join(", ") : "—"],
          ["Generated", formatDateTime(String(content?.generated_at ?? ""))],
        ]} />
        {waiting ? (
          <div className="rounded-md border border-warning/40 bg-warning-bg p-3">
            <p className="text-[13px] font-medium text-warning">This snapshot is waiting for your decision.</p>
            <p className="mt-1 text-xs text-muted">Approving binds the decision to snapshot v{snapshot.version}, hash <span className="font-mono">{snapshot.content_sha256}</span>. Planning can only start from an approved snapshot.</p>
            <div className="mt-2 flex gap-2">
              <Button variant="primary" onClick={() => { setConfirmed(false); setOpen("approved"); }}>Review and approve</Button>
              <Button onClick={() => { setConfirmed(false); setOpen("rejected"); }}>Reject</Button>
            </div>
          </div>
        ) : (
          <p className="text-xs text-muted">{run ? `Approval state of the latest run: ${humanize(run.approval)}.` : "Approval happens on a brief run that is waiting for a decision."}</p>
        )}
      </div>
      <ConfirmDialog
        open={open !== null}
        onClose={() => setOpen(null)}
        title={open === "approved" ? "Approve the Engineering Brief" : "Reject the Engineering Brief"}
        confirmLabel={open === "approved" ? "Approve snapshot" : "Reject snapshot"}
        tone={open === "approved" ? "primary" : "danger"}
        canConfirm={confirmed}
        onConfirm={async () => {
          if (!waiting || !run) return;
          await intelligence.approveBrief(projectId, run.id, { decision: open ?? "rejected", content_sha256: snapshot.content_sha256, note: note.trim() || undefined });
          await client.invalidateQueries({ queryKey: ["brief-run", projectId, run.id] });
          await client.invalidateQueries({ queryKey: ["intelligence", projectId] });
        }}
      >
        {snapshot && (
          <KeyValue columns={1} items={[
            ["Snapshot", `v${snapshot.version} (${snapshot.validation_status})`],
            ["Exact content hash", <span key="h" className="font-mono text-xs break-all">{snapshot.content_sha256}</span>],
          ]} />
        )}
        <Field label="Note (optional)">{(p) => <Textarea {...p} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <Checkbox label="I reviewed the specification above and understand this decision is recorded under my identity." checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
      </ConfirmDialog>
    </Panel>
  );
}
