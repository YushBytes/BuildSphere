"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  FlaskConical,
  Play,
  Square,
  UserRound,
  X,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { RevalidationContext } from "@/components/insights/revalidation-context";
import { ApiError, itemsOf, request } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import styles from "./testing.module.css";
import {
  PlanEditor,
  type EditablePlan,
  type LabStep as Step,
} from "./plan-editor";

type Evidence = {
  id: string;
  title: string;
  artifact_id: string;
  sha256: string;
  assertion: boolean | null;
  error: string | null;
  phase: string;
  attempted_step?: Step;
  limits?: {
    aria_truncated: boolean;
    console_dropped: number;
    network_dropped: number;
  };
  duration_ms: number;
  dom: string;
  path: string;
  console: { type: string; text: string }[];
  network: {
    url: string;
    method: string;
    status?: number;
    error?: string;
    blocked_reason?: string;
  }[];
  accessibility: {
    status: string;
    reason?: string;
    violations?: { id: string; impact: string; description: string }[];
    incomplete?: number;
  };
};
type Session = {
  id: string;
  project_id: string;
  status: string;
  goal: string;
  plan_hash: string;
  reason: string | null;
  simulated_persona: true;
  target: {
    kind: string;
    url: string;
    viewport: string;
    version_id: string | null;
    allow_disposable_mutations: boolean;
  };
  plan: { persona?: string; task?: string; steps?: Step[] };
  evidence: Evidence[];
  interpretation: {
    findings: {
      observation: string;
      recommendation: string;
      evidence_ids: string[];
    }[];
  } | null;
};

const active = ["planning", "running", "cancelling"];

export default function UserTestingLab() {
  const { projectId } = useParams<{ projectId: string }>();
  const client = useQueryClient();
  const base = `/v1/projects/${projectId}/user-testing`;
  const [target, setTarget] = useState("preview");
  const [replayPlan, setReplayPlan] = useState<{
    version: string;
    plan: EditablePlan;
  }>();
  const [url, setUrl] = useState("");
  const [paths, setPaths] = useState("/");
  const [source, setSource] = useState("");
  const [viewport, setViewport] = useState("desktop");
  const [goal, setGoal] = useState("");
  const [authorized, setAuthorized] = useState(false);
  const [mutations, setMutations] = useState(false);
  const [selected, setSelected] = useState("");
  const [frame, setFrame] = useState<number | null>(null);
  const [replay, setReplay] = useState(false);
  const [showPlanning, setShowPlanning] = useState(false);
  const [tab, setTab] = useState("observations");
  const [editing, setEditing] = useState(false);
  const sessions = useQuery({
    queryKey: ["user-testing-sessions", projectId],
    refetchInterval: 2500,
    queryFn: ({ signal }) =>
      request<{ items: Session[] }>(`${base}/sessions`, { signal, retries: 0 }),
  });
  const id = selected || sessions.data?.items[0]?.id || "";
  const detail = useQuery<Session>({
    queryKey: ["user-testing-session", projectId, id],
    enabled: !!id,
    refetchInterval: (query) =>
      [...active, "cleanup_pending"].includes(query.state.data?.status ?? "")
        ? 1200
        : false,
    queryFn: ({ signal }) =>
      request<Session>(`${base}/sessions/${id}`, { signal, retries: 0 }),
  });
  const current = detail.data;
  const preview = useQuery({
    queryKey: ["private-preview", projectId],
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        return await request<{ id: string; version_id: string; stage: string }>(
          `/v1/projects/${projectId}/preview/runs/current`,
          { signal, retries: 0 },
        );
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
  });
  const snapshots = useQuery({
    queryKey: ["testing-source-versions", projectId],
    queryFn: ({ signal }) => repository.snapshots(projectId, signal),
  });
  const analyses = useQuery({
    queryKey: ["analyses", projectId],
    queryFn: ({ signal }) => repository.analyses(projectId, signal),
  });
  const selectedAnalysis = itemsOf(analyses.data).find(
    (item) =>
      item.snapshot_id === current?.target.version_id &&
      item.status === "ready",
  );
  const create = useMutation({
    mutationFn: (plan?: EditablePlan) =>
      request<Session>(`${base}/plans`, {
        method: "POST",
        timeoutMs: 180_000,
        body: {
          goal,
          plan,
          target: {
            kind: target,
            authorized,
            viewport,
            allow_disposable_mutations: target === "preview" && mutations,
            ...(target === "preview"
              ? {
                  preview_run_id: preview.data?.id,
                  version_id: preview.data?.version_id,
                }
              : {
                  url,
                  allowed_paths: paths
                    .split("\n")
                    .map((value) => value.trim())
                    .filter(Boolean),
                  version_id: source || null,
                }),
          },
        },
      }),
    onSuccess: (row) => {
      if (row.project_id !== projectId) return;
      setSelected(row.id);
      setFrame(null);
      setShowPlanning(false);
      client.setQueryData(
        ["user-testing-session", row.project_id, row.id],
        row,
      );
      void client.invalidateQueries({
        queryKey: ["user-testing-sessions", projectId],
      });
    },
  });
  const action = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: unknown }) =>
      request<Session>(`${base}/sessions/${id}/${name}`, {
        method: name === "plan" ? "PUT" : "POST",
        body,
        timeoutMs: 100_000,
      }),
    onSuccess: (row) => {
      client.setQueryData(
        ["user-testing-session", row.project_id, row.id],
        row,
      );
      if (row.id === id && row.project_id === projectId) setEditing(false);
      void client.invalidateQueries({
        queryKey: ["user-testing-sessions", projectId],
      });
    },
  });
  const measuredFrames =
    current?.evidence.filter((item) => item.phase === "execution") ?? [];
  const planningFrames =
    current?.evidence.filter((item) => item.phase === "planning") ?? [];
  const frames = showPlanning
    ? planningFrames
    : measuredFrames.length
      ? measuredFrames
      : (current?.evidence ?? []);
  const frameIndex =
    frame === null
      ? Math.max(0, frames.length - 1)
      : Math.min(frame, Math.max(0, frames.length - 1));
  const observation = frames[frameIndex];
  useEffect(() => {
    if (!replay || frames.length < 2) return;
    const timer = setTimeout(() => {
      if (frameIndex >= frames.length - 1) setReplay(false);
      else setFrame(frameIndex + 1);
    }, 1400);
    return () => clearTimeout(timer);
  }, [replay, frames.length, frameIndex]);
  const busy = create.isPending || action.isPending;
  const error = create.error ?? action.error ?? detail.error ?? sessions.error;
  const passed = frames.filter((item) => item.assertion === true).length;
  const failed = frames.filter((item) => item.assertion === false).length;
  const slowest = measuredFrames
    .filter((item) => item.attempted_step)
    .reduce<Evidence | null>(
      (found, item) =>
        !found || item.duration_ms > found.duration_ms ? item : found,
      null,
    );
  const firstFailure = measuredFrames.find((item) => item.assertion === false);
  return (
    <section className={styles.workspace} aria-labelledby="user-testing-title">
      <header className={styles.heading}>
        <div>
          <h1 id="user-testing-title">AI User Testing Lab</h1>
          <p>Simulated AI personas. Actual browser evidence.</p>
        </div>
        <Link href={`/projects/${projectId}/preview`}>
          Deployment Preview <ArrowRight size={15} />
        </Link>
      </header>
      {preview.data?.stage === "running" && target === "preview" && (
        <nav aria-label="Private preview workflow" className="mb-5 flex flex-wrap items-center gap-x-5 border-y border-border text-sm">
          <span className="mr-auto py-2 text-muted">Testing preview <code>{preview.data.version_id.slice(0, 12)}</code></span>
          <Link className="inline-flex min-h-11 items-center text-accent underline" href={`/projects/${projectId}/backend-testing`} prefetch={false}>Continue to API testing</Link>
        </nav>
      )}
      {error && (
        <p role="alert" className={styles.alert}>
          {error.message}
        </p>
      )}
      <RevalidationContext
        projectId={projectId}
        tool="user-testing"
        activeVersion={preview.data?.version_id}
        onSession={setSelected}
        onUse={(context) => {
          setReplayPlan(
            context.replay_plan
              ? {
                  version: context.version_id,
                  plan: context.replay_plan as EditablePlan,
                }
              : undefined,
          );
          setSelected("");
          setGoal(context.goal);
          setTarget("preview");
          setAuthorized(false);
          setMutations(false);
          setViewport(context.target.viewport || "desktop");
        }}
      />
      <div className={styles.layout} data-session={!!current}>
        <aside className={styles.setup} aria-label="Test setup">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setFrame(null);
              setShowPlanning(false);
              setReplay(false);
              setEditing(false);
              create.mutate(undefined);
            }}
          >
            <h2>Design a test</h2>
            <label>
              Target
              <select
                value={target}
                onChange={(event) => {
                  setTarget(event.target.value);
                  setAuthorized(false);
                  setMutations(false);
                }}
              >
                <option value="preview">Private deployment preview</option>
                <option value="website">Authorized live website</option>
              </select>
            </label>
            {target === "preview" ? (
              <p className={styles.scope}>
                {preview.data?.stage === "running"
                  ? `Running version ${preview.data.version_id.slice(0, 8)}`
                  : "Start an interactive private preview to test an imported application."}
              </p>
            ) : (
              <>
                <label>
                  HTTPS website
                  <input
                    type="url"
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    required
                    maxLength={512}
                  />
                </label>
                <label>
                  Approved read-only paths
                  <textarea
                    value={paths}
                    onChange={(event) => setPaths(event.target.value)}
                    rows={3}
                    required
                  />
                </label>
                <small>
                  One exact path per line, including required assets. GET
                  requests only. Cookies and credentials are omitted.
                </small>
                <label>
                  Optional source version
                  <select
                    value={source}
                    onChange={(event) => setSource(event.target.value)}
                  >
                    <option value="">No source linkage</option>
                    {itemsOf(snapshots.data).map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.id.slice(0, 12)}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
            <label>
              Viewport
              <select
                value={viewport}
                onChange={(event) => setViewport(event.target.value)}
              >
                <option value="desktop">Desktop</option>
                <option value="mobile">Mobile emulation</option>
              </select>
            </label>
            <label>
              What should the simulated user accomplish?
              <textarea
                value={goal}
                onChange={(event) => setGoal(event.target.value)}
                minLength={8}
                maxLength={400}
                rows={3}
                required
              />
            </label>
            <label className={styles.consent}>
              <input
                type="checkbox"
                checked={authorized}
                onChange={(event) => setAuthorized(event.target.checked)}
                required
              />
              I own this target or have permission to test the approved scope.
            </label>
            {target === "preview" && (
              <label className={styles.consent}>
                <input
                  type="checkbox"
                  checked={mutations}
                  onChange={(event) => setMutations(event.target.checked)}
                />
                Allow interactions using disposable preview data.
              </label>
            )}
            <button
              className={styles.primary}
              disabled={
                busy ||
                !authorized ||
                (target === "preview" && preview.data?.stage !== "running")
              }
            >
              {create.isPending
                ? "Observing application and generating a plan…"
                : "Generate persona and task"}
            </button>
            {replayPlan &&
              target === "preview" &&
              replayPlan.version === preview.data?.version_id && (
                <button
                  type="button"
                  disabled={
                    busy ||
                    !authorized ||
                    mutations ||
                    preview.data?.stage !== "running"
                  }
                  onClick={() => create.mutate(replayPlan.plan)}
                >
                  Review original browser assertions
                </button>
              )}
          </form>
          <nav className={styles.sessions} aria-label="Testing sessions">
            <h2>Sessions</h2>
            {sessions.data?.items.map((row) => (
              <button
                key={row.id}
                aria-current={id === row.id ? "true" : undefined}
                onClick={() => {
                  setSelected(row.id);
                  setFrame(null);
                  setShowPlanning(false);
                  setReplay(false);
                  setEditing(false);
                }}
              >
                <span>{row.plan.task || row.goal}</span>
                <small>
                  {row.id === current?.id ? current.status : row.status} ·{" "}
                  {row.target.viewport}
                </small>
              </button>
            ))}
            {!sessions.data?.items.length && (
              <p>Generated plans and measured sessions appear here.</p>
            )}
          </nav>
        </aside>
        <div className={styles.stage}>
          {!current ? (
            <div className={styles.empty}>
              <FlaskConical size={42} />
              <h2>Observe. Test. Inspect the evidence.</h2>
              <p>
                Choose an authorized target and a task. Local AI proposes a
                persona and reviewable steps before execution.
              </p>
            </div>
          ) : (
            <>
              <header className={styles.runHeader}>
                <div>
                  <span className={styles.status} data-state={current.status}>
                    {current.status}
                  </span>
                  <h2>{current.plan.task || current.goal}</h2>
                </div>
                <div className={styles.actions}>
                  {current.status === "review" && (
                    <>
                      <button
                        disabled={busy}
                        onClick={() => setEditing((value) => !value)}
                      >
                        Edit plan
                      </button>
                      <button
                        className={styles.primary}
                        disabled={busy || editing}
                        onClick={() =>
                          action.mutate({
                            name: "execute",
                            body: {
                              approve_plan: true,
                              plan_hash: current.plan_hash,
                            },
                          })
                        }
                      >
                        <Play size={15} />
                        Approve and run
                      </button>
                    </>
                  )}
                  {active.includes(current.status) && (
                    <button
                      disabled={action.isPending || create.isPending}
                      onClick={() => action.mutate({ name: "cancel" })}
                    >
                      <Square size={15} />
                      Cancel test
                    </button>
                  )}
                  {["passed", "failed", "cancelled"].includes(current.status) &&
                    frames.length > 0 && (
                      <button
                        disabled={busy}
                        onClick={() => action.mutate({ name: "interpret" })}
                      >
                        {action.isPending
                          ? "Interpreting evidence…"
                          : "Generate recommendations"}
                      </button>
                    )}
                </div>
              </header>
              {current.reason && (
                <p className={styles.alert} role="status">
                  {current.reason}
                </p>
              )}
              {current.plan.persona && (
                <p className={styles.persona}>
                  <UserRound size={18} />
                  <span>
                    <strong>Simulated AI persona</strong>{" "}
                    {current.plan.persona.replaceAll("_", " ")}
                  </span>
                </p>
              )}
              {current.status === "review" && !editing && (
                <ol className={styles.planned} aria-label="Planned test steps">
                  {current.plan.steps?.map((step, index) => (
                    <li key={index}>
                      <strong>{step.title}</strong>
                      <p>
                        {step.action} {step.name || step.role}
                      </p>
                      <small>
                        Assert {step.assertion.replaceAll("_", " ")}{" "}
                        {step.expected}
                      </small>
                    </li>
                  ))}
                </ol>
              )}
              {editing && (
                <div className={styles.editor}>
                  <PlanEditor
                    key={current.plan_hash}
                    plan={current.plan as EditablePlan}
                    busy={busy}
                    onSave={(plan) =>
                      action.mutate({ name: "plan", body: plan })
                    }
                    onCancel={() => setEditing(false)}
                  />
                </div>
              )}
              <ol
                className={styles.journey}
                aria-label={
                  showPlanning
                    ? "Planning observation"
                    : "Observed user journey"
                }
              >
                {frames.map((item, index) => (
                  <li key={item.id}>
                    <button
                      aria-current={frameIndex === index ? "step" : undefined}
                      onClick={() => {
                        setSelected(id);
                        setFrame(index);
                        setReplay(false);
                      }}
                    >
                      <span
                        className={styles.node}
                        data-outcome={
                          item.assertion === false
                            ? "failed"
                            : item.assertion === true
                              ? "passed"
                              : "observed"
                        }
                      >
                        {item.assertion === false ? (
                          <X size={15} />
                        ) : item.assertion === true ? (
                          <Check size={15} />
                        ) : index === 0 ? (
                          "●"
                        ) : (
                          index
                        )}
                      </span>
                      <span>
                        {item.title}
                        <small>
                          {item.assertion === null
                            ? "Observed"
                            : item.assertion
                              ? "Assertion passed"
                              : "Assertion failed"}{" "}
                          · {item.duration_ms} ms
                        </small>
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
              {observation && (
                <>
                  <div className={styles.frameBar}>
                    <span>
                      {observation.id} · {observation.path} ·{" "}
                      {current.target.viewport}
                    </span>
                    {planningFrames.length > 0 && measuredFrames.length > 0 && (
                      <button
                        onClick={() => {
                          setShowPlanning((value) => !value);
                          setFrame(null);
                          setReplay(false);
                        }}
                      >
                        {showPlanning ? "Executed journey" : "Planning context"}
                      </button>
                    )}
                    {active.includes(current.status) && frame !== null && (
                      <button
                        onClick={() => {
                          setFrame(null);
                          setReplay(false);
                        }}
                      >
                        Follow latest evidence
                      </button>
                    )}
                    <button
                      disabled={frames.length < 2}
                      onClick={() => {
                        setFrame(0);
                        setReplay((value) => !value);
                      }}
                    >
                      {replay ? "Pause replay" : "Replay observed steps"}
                    </button>
                  </div>
                  <div className={styles.browser}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={`/api/bs${base}/sessions/${id}/screens/${observation.id}`}
                      alt={`Actual browser evidence for ${observation.title}`}
                    />
                  </div>
                  <div className={styles.metrics}>
                    <span>{passed} deterministic assertions passed</span>
                    <span>{failed} failed</span>
                    <span>
                      {frames.reduce(
                        (sum, item) => sum + (item.duration_ms || 0),
                        0,
                      )}{" "}
                      ms measured browser work
                    </span>
                  </div>
                  {slowest && (
                    <p className={styles.scope}>
                      Measured friction:{" "}
                      {firstFailure
                        ? `first failed assertion at “${firstFailure.title}”. `
                        : "No failed assertions recorded. "}
                      Slowest recorded step: {slowest.title},{" "}
                      {slowest.duration_ms} ms including capture overhead. This
                      does not measure human hesitation.
                    </p>
                  )}
                  <div
                    className={styles.tabs}
                    role="group"
                    aria-label="Evidence view"
                  >
                    {[
                      "observations",
                      "console",
                      "network",
                      "accessibility",
                      "recommendations",
                    ].map((item) => (
                      <button
                        key={item}
                        aria-pressed={tab === item}
                        onClick={() => setTab(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                  <div className={styles.inspector}>
                    {observation.limits && (
                      <p>
                        Bounded evidence:{" "}
                        {observation.limits.aria_truncated
                          ? "ARIA excerpt truncated"
                          : "ARIA excerpt within limit"}
                        ; {observation.limits.console_dropped} console events
                        and {observation.limits.network_dropped} network events
                        omitted by retention limits.
                      </p>
                    )}
                    {tab === "observations" && (
                      <>
                        <h3>Observed browser state</h3>
                        {observation.error && (
                          <p role="status">{observation.error}</p>
                        )}
                        <pre>{observation.dom}</pre>
                        <p>
                          Step replay shows captured states. Human emotions,
                          continuous video and heatmaps are unavailable.
                        </p>
                        {current.target.version_id && (
                          <p className={styles.links}>
                            <Link
                              href={`/projects/${projectId}/code?version=${current.target.version_id}`}
                            >
                              Open Code Explorer
                            </Link>
                            {selectedAnalysis && (
                              <Link
                                href={`/projects/${projectId}/xray?analysis=${selectedAnalysis.id}`}
                              >
                                Open source context in X-Ray
                              </Link>
                            )}
                            <Link href={`/projects/${projectId}/artifacts`}>
                              Inspect evidence artifacts
                            </Link>
                          </p>
                        )}
                      </>
                    )}
                    {tab === "console" && (
                      <>
                        <h3>Actual console events</h3>
                        {observation.console?.length ? (
                          observation.console.map((entry, index) => (
                            <pre key={index}>
                              {entry.type} · {entry.text}
                            </pre>
                          ))
                        ) : (
                          <p>
                            No console events were recorded during this step.
                          </p>
                        )}
                      </>
                    )}
                    {tab === "network" && (
                      <>
                        <h3>Actual browser requests</h3>
                        {observation.network?.length ? (
                          <ul>
                            {observation.network.map((entry, index) => (
                              <li key={index}>
                                <code>
                                  {entry.method} {entry.url}
                                </code>
                                <span>
                                  {entry.blocked_reason ||
                                    entry.status ||
                                    entry.error}
                                </span>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p>
                            No network events were recorded during this step.
                          </p>
                        )}
                      </>
                    )}
                    {tab === "accessibility" && (
                      <>
                        <h3>Automated accessibility evidence</h3>
                        <p>
                          {observation.accessibility?.status === "collected"
                            ? `${observation.accessibility.violations?.length ?? 0} recorded violations; ${observation.accessibility.incomplete ?? 0} checks need further review.`
                            : (observation.accessibility?.reason ??
                              "Accessibility evidence unavailable.")}
                        </p>
                        {observation.accessibility?.violations?.map((item) => (
                          <article key={item.id}>
                            <h4>
                              {item.id} · {item.impact}
                            </h4>
                            <p>{item.description}</p>
                          </article>
                        ))}
                        <p>
                          Automated checks and mobile emulation require further
                          human and physical-device validation.
                        </p>
                      </>
                    )}
                    {tab === "recommendations" && (
                      <>
                        <h3>AI interpretations</h3>
                        {current.interpretation?.findings.length ? (
                          current.interpretation.findings.map(
                            (finding, index) => (
                              <article key={index}>
                                <p>{finding.observation}</p>
                                <p>{finding.recommendation}</p>
                                <div className={styles.actions}>
                                  {finding.evidence_ids.map((evidenceId) => (
                                    <button
                                      key={evidenceId}
                                      onClick={() => {
                                        const planning =
                                          evidenceId.startsWith("P");
                                        const index = (
                                          planning
                                            ? planningFrames
                                            : measuredFrames
                                        ).findIndex(
                                          (item) => item.id === evidenceId,
                                        );
                                        if (index < 0) return;
                                        setShowPlanning(planning);
                                        setFrame(index);
                                        setReplay(false);
                                        setTab("observations");
                                      }}
                                    >
                                      {evidenceId}
                                    </button>
                                  ))}
                                </div>
                              </article>
                            ),
                          )
                        ) : (
                          <p>
                            Generate recommendations from the collected
                            measurements and browser evidence.
                          </p>
                        )}
                      </>
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
