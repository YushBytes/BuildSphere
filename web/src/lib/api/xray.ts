import { request } from "./client";
import type { GraphNode, GraphEdge } from "./types";
export interface Group {
    id: string;
    key: string;
    name: string;
    kind: string;
    prefix: string;
    files: number;
    bytes: number;
    entity_kinds: Record<string, number>;
    basis: string;
}
export interface Aggregate {
    source: string;
    target: string;
    kind: string;
    count: number;
}
export interface Hierarchy {
    version_id: string;
    analysis_id: string;
    prefix: string;
    parent: string;
    groups: Group[];
    relationships: Aggregate[];
    scope_files: number;
    loaded_files: number;
    stored_nodes: number;
    stored_edges: number;
    total_groups: number;
    omitted_aggregates: number;
    truncated: boolean;
}
export interface Exploration {
    nodes: GraphNode[];
    edges: GraphEdge[];
    truncated: boolean;
    total_nodes?: number;
    cycle_witnesses?: {
        nodes: string[];
        edges: GraphEdge[];
    }[];
    cycle_scope?: string;
    limits_reached?: string[];
    semantics?: string;
    status?: string;
}
export const coreCategories = "source,database,dependencies,configuration,build,infrastructure";
export function xrayRoot(p: string, v: string, a: string) {
    return `/v1/projects/${encodeURIComponent(p)}/repository/snapshots/${encodeURIComponent(v)}/analyses/${encodeURIComponent(a)}/xray`;
}
export function xrayQuery<T>(root: string, action: string, params: Record<string, string | number | boolean>, signal?: AbortSignal) {
    return request<T>(`${root}/${action}?${new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))}`, { signal });
}
