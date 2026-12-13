import { request } from "./client";
import type { GraphNode } from "./types";
export interface Directory {
  prefix: string;
  items: {
    name: string;
    path: string;
    kind: string;
    files: number;
    language?: string | null;
    category?: string | null;
    content_status?: string | null;
    size_bytes?: number;
  }[];
  total: number;
  offset: number;
  limit: number;
}
export interface SourceRange {
  path: string;
  sha256: string;
  language: string;
  category: string;
  size_bytes: number;
  start_line: number;
  end_line: number;
  total_lines: number;
  lines: string[];
  clipped_lines: number[];
  complete: boolean;
}
export interface Outline {
  version_id?: string;
  analysis_id?: string;
  items: GraphNode[];
  total: number;
  coverage: string;
}
export interface SearchResults {
  items: {
    id?: string;
    path: string;
    line: number | null;
    excerpt: string;
    kind?: string;
    content_status?: string;
  }[];
  total: number | null;
  next_cursor: number | null;
  scanned_files: number;
  semantics?: string;
}
export interface CodeContext {
  code_kind:
    "file" | "function" | "class" | "selection" | "walkthrough" | "interview";
  source_start?: number;
  source_end?: number;
  level: "beginner" | "developer" | "advanced";
}
export function codeRoot(project: string, version: string, analysis: string) {
  return `/v1/projects/${encodeURIComponent(project)}/repository/snapshots/${encodeURIComponent(version)}/analyses/${encodeURIComponent(analysis)}/code`;
}
export function codeQuery<T>(
  root: string,
  action: string,
  params: Record<string, string | number | boolean>,
  signal: AbortSignal,
) {
  return request<T>(
    `${root}/${action}?${new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))}`,
    { signal },
  );
}

/** Context for future authorized integrations; conveys no execution or microphone authority. */
export interface CodeNavigationContext {
  projectId: string;
  versionId: string;
  analysisId: string;
  path: string | null;
  symbolId: string | null;
  range: { start: number; end: number } | null;
  explanationId: string | null;
  walkthroughStepId: string | null;
}
