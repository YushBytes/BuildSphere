import { z } from "zod";

const key = z.string().min(1).max(120);
const graph = z.object({
  version_id: key,
  analysis_id: key,
  truncated: z.boolean(),
  total_nodes: z.number().int().nonnegative().optional(),
  total_edges: z.number().int().nonnegative().optional(),
  entities: z.array(z.object({
    id: key, name: z.string().min(1).max(500), kind: key,
    path: z.string().max(600).nullable(), line: z.number().int().positive().nullable().optional(),
  })).max(200),
  relationships: z.array(z.object({
    id: key, source_id: key, target_id: key, kind: key, method: key.nullable(),
    path: z.string().max(600).nullable().optional(), line: z.number().int().positive().nullable().optional(),
  })).max(400),
});

export type Quality = "cinematic" | "balanced" | "compatibility";
export type View = "overview" | "connections";
export type Shape = "structure" | "source" | "endpoint" | "data" | "symbol" | "dependency";

export const vocabulary: Record<Shape, { label: string; color: string; height: number }> = {
  structure: { label: "Structure", color: "#8797cc", height: .44 },
  source: { label: "Source", color: "#dde3cf", height: 2.2 },
  endpoint: { label: "Endpoint", color: "#69d8fa", height: 1.4 },
  data: { label: "Data model", color: "#a8e1bc", height: .8 },
  symbol: { label: "Symbol", color: "#7fbeb0", height: 1.25 },
  dependency: { label: "Dependency", color: "#bd9cee", height: 1.05 },
};

export interface SceneNode {
  id: string; label: string; kind: string; shape: Shape; group: string;
  source: { path: string; line?: number } | null;
  findings?: number;
}

export interface SceneEdge {
  id: string; from: string; to: string; kind: string; method: string | null;
  provenance: "heuristic" | "derived" | "static" | "unknown";
  source: { path: string; line?: number } | null;
}

export interface SemanticScene {
  id: string; project: string; version: string; analysis: string;
  nodes: SceneNode[]; edges: SceneEdge[]; truncated: boolean;
  totalNodes?: number; totalEdges?: number;
}

function shape(kind: string): Shape {
  if (kind === "file" || kind === "module") return "source";
  if (kind === "endpoint") return "endpoint";
  if (kind === "table") return "data";
  if (kind === "dependency") return "dependency";
  if (["class", "function", "interface", "enum", "type", "constant", "variable"].includes(kind)) return "symbol";
  return "structure";
}

export function sceneFromGraph(input: unknown, scope: { project: string; version: string; analysis: string }): SemanticScene | null {
  const answer = graph.safeParse(input);
  if (!answer.success) return null;
  const data = answer.data;
  if (data.version_id !== scope.version || data.analysis_id !== scope.analysis) return null;
  const ids = new Set(data.entities.map(node => node.id));
  if (ids.size !== data.entities.length || new Set(data.relationships.map(edge => edge.id)).size !== data.relationships.length
    || data.relationships.some(edge => !ids.has(edge.source_id) || !ids.has(edge.target_id))) return null;
  const nodes = data.entities.map((n): SceneNode => ({
    id: n.id, label: n.name, kind: n.kind, shape: shape(n.kind),
    group: n.path ? (n.path.includes("/") ? n.path.split("/")[0]! : "Source root") : vocabulary[shape(n.kind)].label,
    source: n.path ? { path: n.path, line: n.line ?? undefined } : null,
  }));
  const edges = data.relationships.map((e): SceneEdge => ({
    id: e.id, from: e.source_id, to: e.target_id, kind: e.kind, method: e.method,
    provenance: e.method === "heuristic_regex" ? "heuristic" : e.method === "derived" ? "derived"
      : e.method ? "static" : "unknown",
    source: e.path ? { path: e.path, line: e.line ?? undefined } : null,
  }));
  return { ...scope, id: JSON.stringify([scope.project, scope.version, scope.analysis]), nodes, edges, truncated: data.truncated,
    totalNodes: data.total_nodes, totalEdges: data.total_edges };
}

export const profiles = {
  cinematic: { dpr: 2, nodes: 200, edges: 400 },
  balanced: { dpr: 1.25, nodes: 140, edges: 270 },
  compatibility: { dpr: 1, nodes: 80, edges: 120 },
} satisfies Record<Quality, { dpr: number; nodes: number; edges: number }>;

export interface PositionedNode extends SceneNode { x: number; z: number; y?: number }
export interface District { group: string; x: number; z: number; width: number; depth: number; y?: number }
export interface Layout {
  nodes: PositionedNode[]; edges: SceneEdge[]; districts: District[];
  total: number; width: number; depth: number;
}

const byId = <T extends { id: string }>(a: T, b: T) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

export function layoutScene(scene: SemanticScene, selected: string, view: View, quality: Quality, group?: string): Layout {
  const neighbors = new Set([selected]);
  for (const edge of scene.edges) {
    if (edge.from === selected) neighbors.add(edge.to);
    if (edge.to === selected) neighbors.add(edge.from);
  }
  const profile = profiles[quality];
  const chosen = scene.nodes
    .filter(node => (view === "overview" || neighbors.has(node.id)) && (!group || node.group === group))
    .sort((a, b) => Number(b.id === selected) - Number(a.id === selected)
      || Number(neighbors.has(b.id)) - Number(neighbors.has(a.id)) || byId(a, b))
    .slice(0, profile.nodes);
  const placements = new Map<string, SceneNode[]>();
  for (const node of chosen) {
    const group = placements.get(node.group) ?? [];
    group.push(node);
    placements.set(node.group, group);
  }
  const districts: District[] = [];
  const nodes: PositionedNode[] = [];
  const cols = Math.max(1, Math.ceil(Math.sqrt(placements.size)));
  const cell = 4 + Math.ceil(Math.sqrt(Math.max(1, ...[...placements.values()].map(group => group.length)))) * 2;
  const rows = Math.max(1, Math.ceil(placements.size / cols));
  for (const [i, [group, members]] of [...placements].sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0).entries()) {
    const x = (i % cols - (cols - 1) / 2) * cell;
    const z = (Math.floor(i / cols) - (rows - 1) / 2) * cell;
    const side = Math.ceil(Math.sqrt(members.length));
    const groupRows = Math.ceil(members.length / side);
    districts.push({ group, x, z, width: side * 2 + 1.1, depth: groupRows * 2 + 1.1 });
    members.sort(byId).forEach((node, index) => nodes.push({
      ...node, x: x + (index % side - (side - 1) / 2) * 2,
      z: z + (Math.floor(index / side) - (groupRows - 1) / 2) * 2,
    }));
  }
  const visible = new Set(nodes.map(n => n.id));
  const touches = (edge: SceneEdge) => Number(edge.from === selected || edge.to === selected);
  const edges = scene.edges.filter(edge => visible.has(edge.from) && visible.has(edge.to))
    .sort((a,b) => touches(b) - touches(a) || byId(a,b)).slice(0, profile.edges);
  return { nodes, edges, districts, total: scene.nodes.length, width: cols * cell, depth: rows * cell };
}


// Patterns supplement color. Unknown future backend kinds remain inspectable.
export function relationshipStyle(kind: string) {
  const styles: Record<string, { color: string; pattern: "solid" | "dashed" | "dotted"; label: string }> = {
    CONTAINS: { color: "#718d88", pattern: "dotted", label: "Contains" },
    IMPORTS: { color: "#b8a5df", pattern: "dashed", label: "Imports" },
    CALLS: { color: "#7ce0ce", pattern: "solid", label: "Calls" },
    DEPENDS_ON: { color: "#d6b384", pattern: "dashed", label: "Depends on" },
    EXPOSES: { color: "#8dcfff", pattern: "solid", label: "Exposes" },
    IMPLEMENTS: { color: "#c5d6bd", pattern: "dotted", label: "Implements" },
    READS_FROM: { color: "#a6d9b2", pattern: "dashed", label: "Reads from" },
    WRITES_TO: { color: "#e8ac9d", pattern: "solid", label: "Writes to" },
    REFERENCES: { color: "#b4bfd0", pattern: "dotted", label: "References" },
    RELATED_TO: { color: "#a3adae", pattern: "dotted", label: "Related to" },
  };
  return styles[kind] ?? { color: "#b4bfd0", pattern: "dotted" as const, label: kind };
}

export function frameDistance(radius: number, aspect: number, verticalFov: number) {
  const vertical = verticalFov * Math.PI / 360;
  const horizontal = Math.atan(Math.tan(vertical) * Math.max(aspect, .1));
  return radius / Math.sin(Math.min(vertical, horizontal)) * 1.14;
}
