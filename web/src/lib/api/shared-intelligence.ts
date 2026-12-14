import type { CodeContext } from "./code";
import { request } from "./client";
import type { TeachingContext } from "./understanding";

export interface Context {
  project_name: string;
  objective: string | null;
  version: {
    version_id: string;
    manifest_sha256: string;
    commit_sha: string | null;
    analysis_id: string | null;
    analysis_status: string;
    analyzer_version: string | null;
  };
  capabilities: { source: boolean; semantic_graph: boolean };
}

export interface Entity {
  id: string;
  name: string;
  kind: string;
  path: string | null;
}

export interface Semantics {
  entities: Entity[];
  relationships: { id: string; source_id: string; target_id: string; kind: string; method: string | null }[];
  truncated: boolean;
  total_nodes?: number;
  total_edges?: number;
}

export interface Evidence {
  id: string;
  symbol_id: string;
  path: string;
  sha256: string;
  start_line: number;
  end_line: number;
  lines: string[];
}

export interface Job {
  id: string;
  version_id: string;
  analysis_id: string;
  status: string;
  error_message: string | null;
  cached?: boolean;
  result: {
    claims: { id: string; text: string; evidence_ids: string[]; category: "ai_inferred" | "source_confirmed" }[];
    evidence: Evidence[];
    uncertainty: string;
    model: string | null;
    model_digest?: string | null;
    generation_ms?: number | null;
    generation_metrics?: Record<string, number | null>;
    teaching?:{concept_definition:string;concept_origin?:string;next_action?:string;study_question?:string|null;next_reading:{text:string;evidence_ids:string[]}}|null;
  } | null;
}

const root = (project: string) => `/v1/projects/${encodeURIComponent(project)}/repository`;
const analysis = (p: string, v: string, a: string) => `${root(p)}/snapshots/${v}/analyses/${a}`;

export const sharedIntelligence = {
  context: (p: string, v: string, signal: AbortSignal, analysisId?: string) =>
    request<Context>(`${root(p)}/snapshots/${v}/context${analysisId ? `?${new URLSearchParams({analysis_id:analysisId})}` : ""}`, { signal }),
  semantics: (p: string, v: string, a: string, signal: AbortSignal, focus?: string, includeContext = false) =>
    request<Semantics>(`${analysis(p, v, a)}/semantic${focus ? `?${new URLSearchParams({ focus, include_context: String(includeContext) })}` : ""}`, { signal }),
  evidence: (p: string, v: string, a: string, s: string, signal: AbortSignal, line?: number) =>
    request<Evidence>(`${analysis(p, v, a)}/evidence/${s}${line ? `?${new URLSearchParams({ start_line: String(line) })}` : ""}`, { signal }),
  availability: (p: string, signal: AbortSignal) =>
    request<{ available: boolean; model: string }>(`${root(p)}/local-ai`, { signal }),
  submit: (p: string, v: string, a: string, s: string, question: string, teaching?: TeachingContext, regenerate = false, cachedOnly = false, relationshipId?: string, codeContext?: CodeContext) =>
    request<Job>(`${root(p)}/explanations`, {
      method: "POST", body: { version_id: v, analysis_id: a, symbol_id: s, question,
        ...(teaching ? { purpose: teaching.purpose, level: teaching.level, topic_id: teaching.topicId, step_id: teaching.stepId } : {}), relationship_id: relationshipId, regenerate, cached_only: cachedOnly, ...codeContext },
    }),
  job: (p: string, id: string, signal: AbortSignal) =>
    request<Job>(`${root(p)}/explanations/${id}`, { signal }),
  cancel: (p: string, id: string) =>
    request<Job>(`${root(p)}/explanations/${id}/cancel`, { method: "POST" }),
};
