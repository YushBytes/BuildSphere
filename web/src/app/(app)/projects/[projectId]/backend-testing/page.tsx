"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Database,
  FileCode2,
  Network,
  Play,
  Square,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { RevalidationContext } from "@/components/insights/revalidation-context";
import { ApiError, itemsOf, request } from "@/lib/api/client";
import { PlanEditor, type Plan } from "./plan-editor";
import styles from "./testing.module.css";

type Endpoint = {
  method: string;
  path: string;
  summary: string;
  provenance: string;
  source: { path: string; line: number; sha256: string } | null;
  schemas: Record<string, unknown>;
  unsupported: string[];
};
type Discovery = {
  endpoints: Endpoint[];
  internal_traces: string;
  database: string;
};
type Evidence = {
  id: string;
  step: number;
  iteration: number;
  method: string;
  path: string;
  title: string;
  identity: string;
  status: number | null;
  passed: boolean;
  duration_ms: number;
  http_duration_ms?: number;
  request_body: unknown;
  source_association?: { path: string; line: number; sha256: string } | null;
  response: unknown;
  response_headers: unknown;
  error: string | null;
  assertions: {
    kind: string;
    passed: boolean;
    detail?: string;
    pointer?: string;
    expected?: unknown;
    actual?: unknown;
  }[];
  artifact_id: string;
  database_observation: string;
};
type Run = {
  id: string;
  project_id: string;
  status: string;
  goal: string;
  plan: Partial<Plan>;
  plan_hash: string;
  target: {
    kind: string;
    version_id: string | null;
    url?: string;
    allowed_paths: string[];
    allowed_methods: string[];
  };
  discovery: Discovery;
  evidence: Evidence[];
  reason: string | null;
  comparison: {
    regressions: string[];
    compared_requests: number;
    unexecuted_steps: number;
  } | null;
  interpretation: {
    findings: {
      observation: string;
      recommendation: string;
      evidence_ids: string[];
    }[];
  } | null;
};
const active = ["planning", "running", "cancelling"];

export default function BackendTestingLab() {
  const { projectId } = useParams<{ projectId: string }>();
  const cache = useQueryClient();
  const base = `/v1/projects/${projectId}/backend-testing`;
  const [selected, setSelected] = useState("");
  const [frame, setFrame] = useState<string | null>(null);
  const [tab, setTab] = useState("response");
  const [editing, setEditing] = useState(false);
  const [targetKind, setTargetKind] = useState("preview");
  const [replayPlan, setReplayPlan] = useState<{
    version: string;
    plan: Plan;
  }>();
  const [url, setUrl] = useState("");
  const [paths, setPaths] = useState("/health\n/items\n/items/{id}");
  const [methods, setMethods] = useState("GET,POST");
  const [goal, setGoal] = useState("");
  const [spec, setSpec] = useState("");
  const [specAuthorized, setSpecAuthorized] = useState(false);
  const [authorized, setAuthorized] = useState(false);
  const [mutations, setMutations] = useState(false);
  const [load, setLoad] = useState(false);
  const [primary, setPrimary] = useState("");
  const [other, setOther] = useState("");
  const [baseline, setBaseline] = useState("");
  const [repeats, setRepeats] = useState(1);
  const [approveLoad, setApproveLoad] = useState(false);
  const runs = useQuery({
    queryKey: ["backend-runs", projectId],
    queryFn: ({ signal }) =>
      request<{ items: Run[] }>(`${base}/runs`, { signal }),
    refetchInterval: 2500,
  });
  const id = selected || runs.data?.items[0]?.id || "";
  const detail = useQuery<Run>({
    queryKey: ["backend-run", projectId, id],
    enabled: !!id,
    queryFn: ({ signal }) => request<Run>(`${base}/runs/${id}`, { signal }),
    refetchInterval: (q) =>
      active.includes(q.state.data?.status ?? "") ? 1000 : false,
  });
  const current = detail.data;
  const preview = useQuery({
    queryKey: ["backend-preview", projectId],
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
    refetchInterval: 5000,
  });
  const credentials = useQuery({
    queryKey: ["backend-credentials", projectId],
    retry: false,
    queryFn: ({ signal }) =>
      request<{
        items: {
          id: string;
          name: string;
          purpose: string;
          state: string;
          environment_id: string | null;
        }[];
      }>(`/v1/projects/${projectId}/secrets`, { signal, retries: 0 }),
  });
  const sources = useQuery({
    queryKey: ["backend-source-versions", projectId],
    queryFn: ({ signal }) =>
      request<{ items: { id: string }[] }>(
        `/v1/projects/${projectId}/repository/snapshots`,
        { signal },
      ),
  });
  const [source, setSource] = useState("");
  const version =
    targetKind === "preview" ? preview.data?.version_id : source || undefined;
  const analyses = useQuery({
    queryKey: ["backend-source-analyses", projectId],
    queryFn: ({ signal }) =>
      request<{ items: { id: string; snapshot_id: string; status: string }[] }>(
        `/v1/projects/${projectId}/repository/analyses`,
        { signal },
      ),
  });
  const linkedAnalysis = itemsOf(analyses.data).find(
    (item) =>
      item.snapshot_id === current?.target.version_id &&
      item.status === "ready",
  );
  const discovery = useMutation({
    mutationFn: () =>
      request<Discovery>(`${base}/discover`, {
        method: "POST",
        body: {
          version_id: version,
          specification: spec,
          specification_authorized: specAuthorized,
        },
      }),
  });
  const discovered = discovery.data ?? current?.discovery;
  const draft = (): Plan => ({
    title: "Validate the application's response contract",
    steps: [
      {
        title: "Validate API response",
        method: "GET",
        path:
          discovered?.endpoints.find((e) => e.method === "GET")?.path ??
          "/health",
        identity: "none",
        body: null,
        expected_status: 200,
        category: "contract",
        assertions: [
          {
            kind: "json_equals",
            pointer: "/status",
            expected: "ok",
            schema_value: {},
          },
        ],
      },
    ],
  });
  const create = useMutation({
    mutationFn: (plan?: Plan) =>
      request<Run>(`${base}/runs`, {
        method: "POST",
        body: {
          goal,
          version_id: version,
          specification: spec,
          specification_authorized: specAuthorized,
          plan,
          target: {
            kind: targetKind,
            authorized,
            version_id: version,
            preview_run_id:
              targetKind === "preview" ? preview.data?.id : undefined,
            url: targetKind === "external" ? url : "",
            allowed_paths: paths
              .split("\n")
              .map((p) => p.trim())
              .filter(Boolean),
            allowed_methods: methods
              .split(",")
              .map((m) => m.trim().toUpperCase())
              .filter(Boolean),
            disposable_mutations: targetKind === "preview" && mutations,
            external_side_effects: targetKind === "external" && mutations,
            load_approved: load,
            credentials: {
              ...(primary ? { primary } : {}),
              ...(other ? { other } : {}),
            },
          },
        },
      }),
    onSuccess: (row) => {
      setSelected(row.id);
      setFrame(null);
      setEditing(false);
      setApproveLoad(false);
      cache.setQueryData(["backend-run", row.project_id, row.id], row);
      void cache.invalidateQueries({ queryKey: ["backend-runs", projectId] });
    },
  });
  const action = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: unknown }) =>
      request<Run>(`${base}/runs/${id}/${name}`, {
        method: name === "plan" ? "PUT" : "POST",
        body,
        timeoutMs: 110_000,
      }),
    onSuccess: (row) => {
      cache.setQueryData(["backend-run", row.project_id, row.id], row);
      if (row.id === id) {
        setEditing(false);
        if (row.plan_hash !== current?.plan_hash) {
          setBaseline("");
          setApproveLoad(false);
        }
      }
      void cache.invalidateQueries({ queryKey: ["backend-runs", projectId] });
    },
  });
  const summary = useQuery({
    queryKey: ["backend-summary", projectId, id, current?.status],
    enabled: !!id && !active.includes(current?.status ?? ""),
    queryFn: ({ signal }) =>
      request<{
        requests: number;
        samples: number;
        median_ms: number | null;
        p95_ms: number | null;
        rate_limit_rps: number;
      }>(`${base}/runs/${id}/summary`, { signal }),
  });
  const observation =
    current?.evidence.find((item) => item.id === frame) ??
    current?.evidence.at(-1);
  const error =
    create.error ??
    action.error ??
    discovery.error ??
    detail.error ??
    runs.error;
  const busy = create.isPending || action.isPending;
  const secretOptions =
    credentials.data?.items.filter(
      (item) =>
        item.purpose === "other" &&
        item.state === "active" &&
        !item.environment_id,
    ) ?? [];
  return (
    <section
      className={styles.workspace}
      aria-labelledby="backend-testing-title"
    >
      <header className={styles.heading}>
        <div>
          <h1 id="backend-testing-title">Backend Testing Lab</h1>
          <p>
            Follow the request. Validate the contract. Inspect the evidence.
          </p>
        </div>
        <Link href={`/projects/${projectId}/preview`}>
          Deployment Preview <ArrowRight size={16} />
        </Link>
      </header>
      {preview.data?.stage === "running" && targetKind === "preview" && (
        <nav aria-label="Private preview workflow" className="mb-5 flex flex-wrap items-center gap-x-5 border-y border-border text-sm">
          <span className="mr-auto py-2 text-muted">Testing preview <code>{preview.data.version_id.slice(0, 12)}</code></span>
          <Link className="inline-flex min-h-11 items-center text-accent underline" href={`/projects/${projectId}/user-testing`} prefetch={false}>Review browser journeys</Link>
          <Link className="inline-flex min-h-11 items-center text-accent underline" href={`/projects/${projectId}/insights`} prefetch={false}>Inspect project findings</Link>
        </nav>
      )}
      {error && (
        <p role="alert" className={styles.alert}>
          {error.message}
        </p>
      )}
      <RevalidationContext
        projectId={projectId}
        tool="backend-testing"
        activeVersion={preview.data?.version_id}
        onSession={setSelected}
        onUse={(context) => {
          setReplayPlan(
            context.replay_plan
              ? {
                  version: context.version_id,
                  plan: context.replay_plan as Plan,
                }
              : undefined,
          );
          setSelected("");
          setGoal(context.goal);
          setTargetKind("preview");
          setAuthorized(false);
          setMutations(false);
          setLoad(false);
          setApproveLoad(false);
          if (context.target.allowed_paths)
            setPaths(context.target.allowed_paths.join("\n"));
          if (context.target.allowed_methods)
            setMethods(context.target.allowed_methods.join(","));
          setPrimary(context.target.credentials?.primary || "");
          setOther(context.target.credentials?.other || "");
        }}
      />
      <div className={styles.layout} data-active={!!current}>
        <aside className={styles.setup} aria-label="Experiment setup">
          <h2>Target and discovery</h2>
          <label>
            Target
            <select
              value={targetKind}
              onChange={(e) => {
                setTargetKind(e.target.value);
                setAuthorized(false);
                setMutations(false);
              }}
            >
              <option value="preview">Private preview</option>
              <option value="external">Authorized HTTPS API</option>
            </select>
          </label>
          {targetKind === "preview" ? (
            <p>
              {preview.data?.stage === "running"
                ? `Running version ${preview.data.version_id.slice(0, 8)}`
                : "Start a private preview before executing tests."}
            </p>
          ) : (
            <>
              <label>
                HTTPS API origin
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
              </label>
              <label>
                Optional source version
                <select
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                >
                  <option value="">No source association</option>
                  {itemsOf(sources.data).map((item) => (
                    <option key={item.id}>{item.id}</option>
                  ))}
                </select>
              </label>
            </>
          )}
          <details>
            <summary>Authorized OpenAPI specification</summary>
            <label>
              OpenAPI JSON or YAML
              <textarea
                rows={5}
                maxLength={65536}
                value={spec}
                onChange={(e) => setSpec(e.target.value)}
              />
            </label>
            <label className={styles.consent}>
              <input
                type="checkbox"
                checked={specAuthorized}
                onChange={(e) => setSpecAuthorized(e.target.checked)}
              />
              I authorize ingestion of this specification.
            </label>
            <p>OpenAPI 3.0/3.1. Servers never grant request authority.</p>
          </details>
          <button
            disabled={discovery.isPending || (!version && !spec)}
            onClick={() => discovery.mutate()}
          >
            Discover APIs
          </button>
          {discovered && (
            <nav aria-label="Discovered APIs" className={styles.catalog}>
              {discovered.endpoints.map((operation, index) => (
                <button
                  key={index}
                  onClick={() => {
                    setPaths((old) =>
                      Array.from(new Set([...old.split("\n"), operation.path]))
                        .filter(Boolean)
                        .join("\n"),
                    );
                    setMethods((old) =>
                      Array.from(
                        new Set([...old.split(","), operation.method]),
                      ).join(","),
                    );
                  }}
                >
                  <code>
                    {operation.method} {operation.path}
                  </code>
                  {operation.unsupported.length > 0 && (
                    <small>{operation.unsupported.join("; ")}</small>
                  )}
                  <small>
                    {operation.provenance === "static_source"
                      ? "Source-confirmed declaration"
                      : "Declared contract"}
                  </small>
                </button>
              ))}
              {!discovered.endpoints.length && (
                <p>
                  No supported routes discovered. Review a manual scenario or
                  supply a supported specification.
                </p>
              )}
            </nav>
          )}
          <details open>
            <summary>Reviewed scope</summary>
            <label>
              Approved paths
              <textarea
                aria-label="Approved paths"
                rows={4}
                value={paths}
                onChange={(e) => setPaths(e.target.value)}
              />
            </label>
            <small>
              One path per line. {"{id}"} permits one bounded identifier.
            </small>
            <label>
              Approved methods
              <input
                value={methods}
                onChange={(e) => setMethods(e.target.value)}
              />
            </label>
          </details>
          <details>
            <summary>Credential profiles</summary>
            <p>
              Project administrators can select managed test credentials. Values
              are never displayed here.
            </p>
            {(["primary", "other"] as const).map((alias) => (
              <label key={alias}>
                {alias === "primary"
                  ? "Primary credential"
                  : "Other-owner credential"}
                <select
                  value={alias === "primary" ? primary : other}
                  onChange={(e) =>
                    (alias === "primary" ? setPrimary : setOther)(
                      e.target.value,
                    )
                  }
                >
                  <option value="">No credential</option>
                  {secretOptions.map((item) => (
                    <option key={item.id} value={`secret:${item.id}`}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
            <Link href={`/projects/${projectId}/secrets`}>
              Manage test credentials
            </Link>
          </details>
          <label>
            Testing goal
            <textarea
              aria-label="Testing goal"
              rows={3}
              minLength={8}
              maxLength={400}
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
            />
          </label>
          <label className={styles.consent}>
            <input
              type="checkbox"
              checked={authorized}
              onChange={(e) => setAuthorized(e.target.checked)}
            />
            I authorize these target paths, methods and selected credentials.
          </label>
          <label className={styles.consent}>
            <input
              type="checkbox"
              checked={mutations}
              onChange={(e) => setMutations(e.target.checked)}
            />
            {targetKind === "preview"
              ? "Allow disposable preview mutations."
              : "Explicitly approve external side effects within this scope."}
          </label>
          <label className={styles.consent}>
            <input
              type="checkbox"
              checked={load}
              onChange={(e) => setLoad(e.target.checked)}
            />
            Authorize bounded GET/HEAD load tests up to 30 requests and 2
            requests/second.
          </label>
          <button
            className={styles.primary}
            disabled={
              busy ||
              !authorized ||
              goal.length < 8 ||
              (targetKind === "preview" && preview.data?.stage !== "running")
            }
            onClick={() => create.mutate(undefined)}
          >
            Generate AI scenario
          </button>
          <button
            disabled={
              busy ||
              !authorized ||
              goal.length < 8 ||
              (targetKind === "preview" && preview.data?.stage !== "running")
            }
            onClick={() => create.mutate(draft())}
          >
            Create manual scenario
          </button>
          {replayPlan &&
            targetKind === "preview" &&
            replayPlan.version === preview.data?.version_id && (
              <button
                disabled={
                  busy ||
                  !authorized ||
                  mutations ||
                  load ||
                  preview.data?.stage !== "running"
                }
                onClick={() => create.mutate(replayPlan.plan)}
              >
                Review original read-only scenario
              </button>
            )}
          <nav className={styles.history} aria-label="Backend experiments">
            <h2>Experiments</h2>
            {runs.data?.items.map((row) => (
              <button
                key={row.id}
                aria-current={id === row.id ? "true" : undefined}
                onClick={() => {
                  setSelected(row.id);
                  setApproveLoad(false);
                  setFrame(null);
                  setEditing(false);
                }}
              >
                {row.plan.title || row.goal}
                <small>
                  {row.id === current?.id ? current.status : row.status}
                </small>
              </button>
            ))}
          </nav>
        </aside>
        <div className={styles.stage}>
          {!current ? (
            <div className={styles.empty}>
              <Network size={46} />
              <h2>An API contract becomes a measured pathway.</h2>
              <p>
                Discover real routes, review a scenario, then execute requests
                within an explicit authorization grant.
              </p>
            </div>
          ) : (
            <>
              <header className={styles.runHeader}>
                <div>
                  <span className={styles.status} data-state={current.status}>
                    {current.status}
                  </span>
                  <h2>{current.plan.title || current.goal}</h2>
                </div>
                <div className={styles.actions}>
                  {current.status === "review" && (
                    <>
                      <button
                        onClick={() => setEditing((v) => !v)}
                        disabled={busy}
                      >
                        Edit scenario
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
                              repeats,
                              approve_load: approveLoad,
                              baseline_id: baseline || null,
                            },
                          })
                        }
                      >
                        <Play size={16} />
                        Approve and execute
                      </button>
                    </>
                  )}
                  {active.includes(current.status) && (
                    <button
                      disabled={action.isPending}
                      onClick={() => action.mutate({ name: "cancel" })}
                    >
                      <Square size={16} />
                      Cancel experiment
                    </button>
                  )}
                  {["passed", "failed", "cancelled"].includes(current.status) &&
                    current.evidence.length > 0 && (
                      <>
                        <button
                          disabled={busy}
                          onClick={() => action.mutate({ name: "interpret" })}
                        >
                          {action.isPending
                            ? "Interpreting evidence…"
                            : "Diagnose measured results"}
                        </button>
                        <button
                          disabled={busy || !authorized}
                          onClick={() => {
                            setBaseline(current.id);
                            create.mutate(current.plan as Plan);
                          }}
                        >
                          New run from reviewed scenario
                        </button>
                      </>
                    )}
                </div>
              </header>
              {current.reason && (
                <p role="status" className={styles.alert}>
                  {current.reason}
                </p>
              )}
              {current.status === "review" && (
                <div className={styles.approval}>
                  <p>
                    Pinned target:{" "}
                    {current.target.kind === "preview"
                      ? `private version ${current.target.version_id?.slice(0, 8)}`
                      : current.target.url}
                    . This experiment retains its original authorization grant.
                  </p>
                  <p>
                    Approve the saved scenario before sending any request. AI
                    proposals can be incorrect; expected status alone is
                    insufficient.
                  </p>
                  <div className={styles.formRow}>
                    <label>
                      GET/HEAD repetitions
                      <input
                        type="number"
                        min={1}
                        max={5}
                        value={repeats}
                        onChange={(e) => {
                          setRepeats(Number(e.target.value));
                          setApproveLoad(false);
                        }}
                      />
                    </label>
                    <label>
                      Regression baseline
                      <select
                        value={baseline}
                        onChange={(e) => setBaseline(e.target.value)}
                      >
                        <option value="">No baseline</option>
                        {runs.data?.items
                          .filter(
                            (row) =>
                              row.id !== id &&
                              row.plan_hash === current.plan_hash &&
                              ["passed", "failed"].includes(row.status),
                          )
                          .map((row) => (
                            <option key={row.id} value={row.id}>
                              {row.plan.title} ({row.id.slice(0, 8)})
                            </option>
                          ))}
                      </select>
                    </label>
                  </div>
                  {repeats > 1 && (
                    <label className={styles.consent}>
                      <input
                        type="checkbox"
                        checked={approveLoad}
                        onChange={(e) => setApproveLoad(e.target.checked)}
                      />
                      Approve this controlled load execution.
                    </label>
                  )}
                </div>
              )}
              {editing ? (
                <div className={styles.editor}>
                  <PlanEditor
                    key={current.plan_hash}
                    plan={current.plan as Plan}
                    busy={busy}
                    onSave={(plan) =>
                      action.mutate({ name: "plan", body: plan })
                    }
                    onCancel={() => setEditing(false)}
                  />
                </div>
              ) : (
                current.status === "review" && (
                  <ol className={styles.review}>
                    {current.plan.steps?.map((step, index) => (
                      <li key={index}>
                        <strong>
                          {step.method} {step.path}
                        </strong>
                        <span>
                          {step.title} · identity {step.identity} · expect{" "}
                          {step.expected_status}
                        </span>
                        <small>
                          {step.assertions
                            .map((a) => `${a.kind} ${a.pointer}`)
                            .join("; ")}
                        </small>
                      </li>
                    ))}
                  </ol>
                )
              )}
              <div
                className={styles.pathway}
                aria-label="Measured API workflow"
                data-running={current.status === "running"}
              >
                {current.evidence.length ? (
                  current.evidence.map((item) => (
                    <button
                      key={item.id}
                      className={styles.lane}
                      data-outcome={item.passed ? "passed" : "failed"}
                      aria-pressed={observation?.id === item.id}
                      onClick={() => setFrame(item.id)}
                    >
                      <span>
                        <small>
                          {item.id} · iteration {item.iteration}
                        </small>
                        <strong>{item.method}</strong>
                        <small>{item.identity || "none"}</small>
                      </span>
                      <i aria-hidden="true" />
                      <span>
                        <code>{item.path}</code>
                        <small>{item.title}</small>
                        {item.source_association && (
                          <small>
                            Source: {item.source_association.path}:
                            {item.source_association.line}
                          </small>
                        )}
                      </span>
                      <i aria-hidden="true" />
                      <span>
                        <strong>{item.status ?? "Unavailable"}</strong>
                        <small>
                          {item.passed
                            ? "Assertions passed"
                            : "Validation failed"}
                        </small>
                        <small>
                          {item.http_duration_ms ?? item.duration_ms} ms
                        </small>
                      </span>
                    </button>
                  ))
                ) : (
                  <div className={styles.unmeasured}>
                    <Network size={24} />
                    <p>
                      {active.includes(current.status)
                        ? "Waiting for actual execution evidence…"
                        : "No requests have been sent for this scenario."}
                    </p>
                  </div>
                )}
              </div>
              {current.comparison && (
                <p className={styles.comparison}>
                  {current.comparison.regressions.length} newly failed request
                  outcomes against the approved baseline;{" "}
                  {current.comparison.compared_requests} requests compared.{" "}
                  {current.comparison.unexecuted_steps} dependent requests were
                  not executed.
                </p>
              )}
              {summary.data && (
                <p className={styles.measurements}>
                  {summary.data.requests} measured requests · HTTP median{" "}
                  {summary.data.median_ms ?? "unavailable"} ms · p95{" "}
                  {summary.data.p95_ms ?? "unavailable"} ms ·{" "}
                  {summary.data.samples} samples. Bounded sequential
                  observations are not production capacity claims.
                </p>
              )}
              {observation && (
                <div className={styles.inspector}>
                  <div
                    className={styles.tabs}
                    role="group"
                    aria-label="HTTP evidence view"
                  >
                    {[
                      "response",
                      "request",
                      "assertions",
                      "source",
                      "diagnostics",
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
                  {tab === "response" && (
                    <>
                      <h3>Measured response · {observation.id}</h3>
                      {observation.error && <p>{observation.error}</p>}
                      <pre>{JSON.stringify(observation.response, null, 2)}</pre>
                      <p>
                        {observation.http_duration_ms ?? "Unavailable"} ms HTTP
                        duration; {observation.duration_ms} ms controller round
                        trip.
                      </p>
                    </>
                  )}
                  {tab === "request" && (
                    <>
                      <h3>Reviewed request</h3>
                      <code>
                        {observation.method} {observation.path}
                      </code>
                      <p>
                        Credential profile: {observation.identity || "none"}.
                        Credential values and response authentication headers
                        are omitted.
                      </p>
                      <pre>
                        {JSON.stringify(observation.request_body, null, 2)}
                      </pre>
                    </>
                  )}
                  {tab === "assertions" && (
                    <>
                      <h3>Deterministic validation</h3>
                      <ul>
                        {observation.assertions.map((assertion, index) => (
                          <li key={index}>
                            <strong>
                              {assertion.passed ? "Passed" : "Failed"} ·{" "}
                              {assertion.kind}
                            </strong>
                            <span>
                              {assertion.pointer} {assertion.detail}
                            </span>
                            {assertion.kind === "json_equals" && (
                              <code>
                                Expected {JSON.stringify(assertion.expected)};
                                observed {JSON.stringify(assertion.actual)}
                              </code>
                            )}
                          </li>
                        ))}
                      </ul>
                      <p>
                        Database evidence:{" "}
                        {observation.database_observation || "not collected"}.
                        Internal execution spans are unavailable.
                      </p>
                    </>
                  )}
                  {tab === "source" && (
                    <>
                      <h3>Source-confirmed associations</h3>
                      {observation.source_association && (
                        <div className={styles.componentPath}>
                          <span>
                            <FileCode2 size={18} />
                            {observation.source_association.path}:
                            {observation.source_association.line}
                          </span>
                          <ArrowRight aria-hidden="true" size={18} />
                          <code>
                            {observation.method} {observation.path}
                          </code>
                          <small>
                            Source declaration association; no internal runtime
                            span is claimed.
                          </small>
                        </div>
                      )}
                      {current.discovery.endpoints
                        .filter((e) => e.source)
                        .map((endpoint, index) => (
                          <p key={index}>
                            <FileCode2 size={15} />
                            {endpoint.source!.path}:{endpoint.source!.line}{" "}
                            exposes {endpoint.method} {endpoint.path}
                          </p>
                        ))}
                      <p>
                        <Database size={15} /> API-observed persistence does not
                        establish an internal SQL trace or transaction
                        guarantee.
                      </p>
                      {current.target.version_id && (
                        <Link
                          href={`/projects/${projectId}/code?version=${current.target.version_id}`}
                        >
                          Open immutable source in Code Explorer
                        </Link>
                      )}
                      {linkedAnalysis && (
                        <Link
                          href={`/projects/${projectId}/xray?analysis=${linkedAnalysis.id}`}
                        >
                          Open source relationships in X-Ray
                        </Link>
                      )}
                      <p>
                        Declared OpenAPI schemas are contracts, not proof that
                        the server implements them.
                      </p>
                    </>
                  )}
                  {tab === "diagnostics" && (
                    <>
                      <h3>AI diagnostic inferences</h3>
                      {current.interpretation?.findings.map(
                        (finding, index) => (
                          <article key={index}>
                            <p>{finding.observation}</p>
                            <p>{finding.recommendation}</p>
                            <div className={styles.actions}>
                              {finding.evidence_ids.map((evidenceId) => (
                                <button
                                  key={evidenceId}
                                  onClick={() => {
                                    setFrame(evidenceId);
                                    setTab("assertions");
                                  }}
                                >
                                  {evidenceId}
                                </button>
                              ))}
                            </div>
                          </article>
                        ),
                      ) ?? (
                        <p>
                          Generate diagnostics after collecting actual HTTP
                          evidence. Inferred causes remain separate from
                          measured assertions.
                        </p>
                      )}
                    </>
                  )}
                  <a
                    href={`/api/bs${base}/runs/${id}/evidence/${observation.id}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open integrity-checked evidence JSON
                  </a>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
