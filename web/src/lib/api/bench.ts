import { request } from "./client";

/** BuildSphere Bench and production readiness contracts (Phase 12). Shapes mirror src/bench/api.py and src/platform/readiness.py. */

export interface BenchSuite {
  key: string;
  version: string;
  name: string;
  description: string;
  category: string;
  status: string;
  dataset_version: string;
  dataset_ref: string;
  dataset_sha256: string;
  evaluator_version: string;
  scoring: { pass_threshold: number; pillars: Record<string, number>; category_pillar: Record<string, string> };
  scoring_sha256: string;
  task_count: number;
  categories?: Record<string, number>;
}

export interface BenchTask {
  key: string;
  category: string;
  difficulty: string;
  kind: string;
  evaluation_method: string;
  control: string | null;
  scripted_only: boolean;
  content_sha256: string;
  dataset_version: string;
}

export interface BenchRun {
  id: string;
  label: string | null;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  suite: string;
  provider_mode: "scripted" | "configured";
  buildsphere_commit: string;
  completed_at: string | null;
  created_at: string;
  started_at: string | null;
  dataset_sha256: string;
  evaluator_version: string;
  scoring_sha256: string;
  task_set_sha256: string;
  provider_config: { mode: string; llm_provider: string; llm_model: string | null; note: string };
  execution_config: { task_keys: string[]; max_tokens: number | null; time_limit_seconds: number };
  boom_run_id: string | null;
  failure_code: string | null;
  progress: { selected: number; finished: number; by_status: Record<string, number> };
  budget: { max_tokens: number | null; tokens_used: number; time_limit_seconds: number };
  totals: {
    summary?: { tasks_selected: number; passed: number; failed: number; errors: number; skipped: number; integrity_failed: number; task_success_rate: number | null };
    pillars?: Record<string, number | null>;
    overall?: number | null;
    result_digest?: string;
  };
  report_artifact_id: string | null;
  report_sha256: string | null;
}

export interface BenchResult {
  task: string;
  category: string;
  status: "passed" | "failed" | "error" | "integrity_failed" | "skipped";
  score: number;
  metrics: Record<string, unknown>;
  evidence: Record<string, unknown>;
  failed_assertions: string[];
  failure_category: string | null;
  task_content_sha256: string;
  duration_ms: number;
  tokens: number;
  provider_attempts: number;
  cost_micros: number | null;
  provider: string | null;
}

export interface BenchComparison {
  baseline: { id: string; label: string | null; suite: string; provider_mode: string; buildsphere_commit: string };
  candidate: { id: string; label: string | null; suite: string; provider_mode: string; buildsphere_commit: string };
  compatible: boolean;
  reasons: string[];
  note?: string;
  regressions?: { task: string; category: string; pillar: string | null; from: string; to: string; failed_assertions: string[] }[];
  improvements?: { task: string; category: string; from: string; to: string }[];
  safety_regressions?: { task: string }[];
  pillar_delta?: Record<string, number | null>;
  overall_delta?: number | null;
  efficiency?: { baseline: { duration_ms: number; tokens: number }; candidate: { duration_ms: number; tokens: number } };
  reproducible?: boolean;
  configuration_changes?: Record<string, [unknown, unknown]>;
}

export interface BenchOverview {
  suites: number;
  runs: number;
  runs_by_status: Record<string, number>;
  latest_run: BenchRun | null;
  latest_completed: BenchRun | null;
}

export interface ReadinessCheck {
  id: string;
  title: string;
  category: string;
  status: "PASS" | "FAIL" | "BLOCKED" | "NOT_CONFIGURED" | "NOT_APPLICABLE" | "UNKNOWN";
  severity: "critical" | "high" | "medium" | "low" | "info";
  verification: string;
  evidence: string;
  explanation: string;
  remediation: string;
  verified_at: string;
}

export interface Readiness {
  evaluated_at: string;
  environment: string;
  summary: Record<string, number>;
  critical_blockers: string[];
  production_ready: boolean | null;
  statement: string;
  checks: ReadinessCheck[];
}

const p = (projectId: string) => `v1/projects/${projectId}/bench`;

export const bench = {
  suites: (signal?: AbortSignal) => request<{ items: BenchSuite[] }>("v1/bench/suites", { signal }),
  suite: (key: string, version: string, signal?: AbortSignal) => request<BenchSuite>(`v1/bench/suites/${key}/${version}`, { signal }),
  tasks: (key: string, version: string, signal?: AbortSignal) => request<{ items: BenchTask[] }>(`v1/bench/suites/${key}/${version}/tasks`, { signal }),
  overview: (projectId: string, signal?: AbortSignal) => request<BenchOverview>(`${p(projectId)}/overview`, { signal }),
  runs: (projectId: string, signal?: AbortSignal) => request<{ items: BenchRun[] }>(`${p(projectId)}/runs`, { signal }),
  run: (projectId: string, id: string, signal?: AbortSignal) => request<BenchRun>(`${p(projectId)}/runs/${id}`, { signal }),
  results: (projectId: string, id: string, signal?: AbortSignal) => request<{ items: BenchResult[] }>(`${p(projectId)}/runs/${id}/results`, { signal }),
  start: (projectId: string, body: { suite_key: string; suite_version: string; provider_mode: "scripted" | "configured"; label?: string; max_tokens?: number; task_keys?: string[] }, idempotencyKey: string) =>
    request<BenchRun>(`${p(projectId)}/runs`, { method: "POST", body, headers: { "Idempotency-Key": idempotencyKey } }),
  cancel: (projectId: string, id: string) => request<BenchRun>(`${p(projectId)}/runs/${id}/cancel`, { method: "POST" }),
  compare: (projectId: string, baseline: string, candidate: string, signal?: AbortSignal) =>
    request<BenchComparison>(`${p(projectId)}/compare?baseline=${encodeURIComponent(baseline)}&candidate=${encodeURIComponent(candidate)}`, { signal }),
  reportUrl: (projectId: string, id: string, format: "json" | "markdown") => `/api/bs/${p(projectId)}/runs/${id}/report?format=${format}`,
};

export const readiness = {
  get: (signal?: AbortSignal) => request<Readiness>("platform/readiness", { signal }),
};
