/**
 * Deterministic layered layout for the Project X-Ray graph (Phase 10). Nodes are placed in columns by kind (structure
 * on the left, code in the middle, interfaces and data on the right) and sorted by path within a column, so the same
 * graph always renders the same way. Pure: no randomness, no DOM. Only nodes and edges returned by the backend are
 * laid out; nothing is invented.
 */
import type { GraphEdge, GraphNode } from "./api/types";

export const KIND_ORDER = ["repository", "directory", "component", "file", "module", "class", "interface", "enum", "type", "function", "constant", "variable", "endpoint", "table", "dependency"];

export interface Positioned {
  node: GraphNode;
  x: number;
  y: number;
}

export interface Layout {
  nodes: Positioned[];
  edges: { edge: GraphEdge; from: Positioned; to: Positioned }[];
  width: number;
  height: number;
  columns: { kind: string; x: number; count: number }[];
}

export const COL_WIDTH = 220;
export const ROW_HEIGHT = 26;
const MARGIN = 40;

export function layoutGraph(nodes: GraphNode[], edges: GraphEdge[]): Layout {
  const kinds = [...new Set(nodes.map((n) => n.kind))].sort((a, b) => {
    const ia = KIND_ORDER.indexOf(a);
    const ib = KIND_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });
  const byId = new Map<string, Positioned>();
  const columns: Layout["columns"] = [];
  let maxRows = 0;
  kinds.forEach((kind, col) => {
    const members = nodes
      .filter((n) => n.kind === kind)
      .sort((a, b) => (a.path ?? "").localeCompare(b.path ?? "") || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
    const x = MARGIN + col * COL_WIDTH;
    columns.push({ kind, x, count: members.length });
    members.forEach((node, row) => byId.set(node.id, { node, x, y: MARGIN + 30 + row * ROW_HEIGHT }));
    maxRows = Math.max(maxRows, members.length);
  });
  const placed = edges
    .map((edge) => ({ edge, from: byId.get(edge.source), to: byId.get(edge.target) }))
    .filter((e): e is { edge: GraphEdge; from: Positioned; to: Positioned } => Boolean(e.from && e.to));
  return {
    nodes: [...byId.values()],
    edges: placed,
    width: MARGIN * 2 + Math.max(1, kinds.length) * COL_WIDTH,
    height: MARGIN * 2 + 30 + maxRows * ROW_HEIGHT,
    columns,
  };
}

/** Nodes matching the filters; edges are kept only when both ends remain visible. */
export function filterGraph(nodes: GraphNode[], edges: GraphEdge[], opts: { kinds: Set<string>; edgeKinds: Set<string>; search: string }) {
  const q = opts.search.trim().toLowerCase();
  const visible = nodes.filter((n) => opts.kinds.has(n.kind) && (!q || n.name.toLowerCase().includes(q) || (n.path ?? "").toLowerCase().includes(q)));
  const ids = new Set(visible.map((n) => n.id));
  return { nodes: visible, edges: edges.filter((e) => opts.edgeKinds.has(e.kind) && ids.has(e.source) && ids.has(e.target)) };
}
