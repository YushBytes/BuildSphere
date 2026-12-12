import { request } from "./client";
import type { Evidence } from "./shared-intelligence";

export type Level = "beginner" | "developer" | "advanced";
export type Purpose = "source" | "overview" | "technology" | "feature" | "workflow" | "lesson" | "interview";
export interface Reference { symbol_id: string; path: string; line: number | null }
export interface StoryStep {
  id: string; title: string; explanation: string; entity_id: string | null;
  evidence: Reference[]; classification: "source_fact" | "derived" | "heuristic" | "unknown";
  relationship_id: string | null; uncertainty: string;
}
export interface Topic {
  id: string; title: string; category: string; basis: string; description: string;
  evidence: Reference[]; steps: StoryStep[]; details: Record<string, unknown>; limitations: string;
}
export interface Understanding {
  schema_version: number; version_id: string; analysis_id: string; analyzer_version: string;
  source_type: string; source_scope: string;
  analysis_current: boolean;
  objective: string | null; topics: Topic[]; counts: Record<string, number>;
  coverage: Record<string, unknown>; unknowns: string[]; excerpt: boolean;
}
export interface TeachingContext {
  topicId: string; stepId?: string; purpose: Purpose; level: Level; prompt: string;
  lineHint?: number;
}
export interface KnowledgeCheck {
  topic_id: string; question: string; options: { id: string; label: string }[]; note: string;
}
const root = (p: string, v: string, a: string) =>
  `/v1/projects/${encodeURIComponent(p)}/repository/snapshots/${encodeURIComponent(v)}/analyses/${encodeURIComponent(a)}/understanding`;
export const understandingApi = {
  context: (p: string, v: string, a: string, signal: AbortSignal) => request<Understanding>(root(p, v, a), { signal }),
  check: (p: string, v: string, a: string, topic: string, signal: AbortSignal) =>
    request<KnowledgeCheck>(`${root(p, v, a)}/check?${new URLSearchParams({ topic_id: topic })}`, { signal }),
  answer: (p: string, v: string, a: string, topic: string, answer: string) =>
    request<{ correct: boolean; feedback: string; evidence: Evidence }>(`${root(p, v, a)}/check`, {
      method: "POST", body: { topic_id: topic, answer },
    }),
};
