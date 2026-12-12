import type { GraphNode, GraphEdge } from "./api/types";
import type { Layout, SceneNode, SceneEdge, Shape, Quality } from "./observatory/scene";
import { profiles } from "./observatory/scene";
export type XrayMode = "Product" | "Journey" | "Architecture";
const form = (kind: string): Shape => kind === "endpoint" ? "endpoint" : kind === "table" ? "data"
    : kind === "dependency" ? "dependency" : ["class", "function", "interface"].includes(kind) ? "symbol"
        : kind === "file" ? "source" : "structure";
const layer = (kind: string) => kind === "endpoint" ? "API boundaries" : kind === "table" ? "Persistence"
    : kind === "dependency" ? "Declared dependencies" : ["class", "function", "interface"].includes(kind) ? "Source symbols" : "Source structure";
/** Spatial bands encode stored entity kinds. Height never implies importance or health. */
export function layoutXray(input: GraphNode[], relationships: GraphEdge[], mode: XrayMode, quality: Quality, selected: string, directedPath = false): Layout {
    const profile = profiles[quality];
    const chosen = [...input].sort((a, b) => Number(b.id === selected) - Number(a.id === selected) || a.id.localeCompare(b.id)).slice(0, profile.nodes);
    const bands = new Map<string, SceneNode[]>();
    for (const node of chosen) {
        const group = mode === "Journey" ? directedPath ? "Directed source pathway" : "Available source entities" : layer(node.kind);
        const members = bands.get(group) ?? [];
        members.push({ id: node.id, label: node.name + (typeof node.attrs.findings_count === "number" && node.attrs.findings_count > 0 ? ` · ${node.attrs.findings_count} path findings (loaded page)` : ""), kind: node.kind, shape: form(node.kind), group, findings: typeof node.attrs.findings_count === "number" ? node.attrs.findings_count : 0,
            source: node.path ? { path: node.path, line: node.line_start ?? undefined } : null });
        bands.set(group, members);
    }
    const nodes: Layout["nodes"] = [], districts: Layout["districts"] = [];
    let extent = 12;
    [...bands].sort(([a], [b]) => a.localeCompare(b)).forEach(([group, members], i) => {
        const side = Math.ceil(Math.sqrt(members.length));
        const rows = Math.ceil(members.length / side), width = side * 2.8 + 3, depth = rows * 2.8 + 3;
        const x = (i - (bands.size - 1) / 2) * 5, z = (i - (bands.size - 1) / 2) * 5, y = i * 4;
        districts.push({ group, x, z, y, width, depth });
        members.forEach((node, j) => nodes.push({ ...node, x: x + (j % side - (side - 1) / 2) * 2.8, z: z + (Math.floor(j / side) - (rows - 1) / 2) * 2.8, y }));
        extent = Math.max(extent, width + Math.abs(x) * 2, depth + Math.abs(z) * 2);
    });
    const ids = new Set(nodes.map(n => n.id));
    const edges: SceneEdge[] = relationships.filter(e => ids.has(e.source) && ids.has(e.target)).slice(0, profile.edges).map(e => {
        const proof = e.evidence as {
            method?: string;
            path?: string;
            line?: number;
        };
        return { id: e.id, from: e.source, to: e.target, kind: e.kind, method: proof.method ?? null,
            provenance: proof.method?.includes("heuristic") ? "heuristic" : proof.method === "derived" ? "derived" : proof.method ? "static" : "unknown",
            source: proof.path ? { path: proof.path, line: proof.line } : null };
    });
    return { nodes, edges, districts, total: input.length, width: extent, depth: extent };
}
/** Overview glyphs are explicitly derived counts, never individual graph entities. */
export function layoutBoundaries(groups: import("./api/xray").Group[], links: import("./api/xray").Aggregate[], quality: Quality): Layout {
    const nodes: Layout["nodes"] = [], districts: Layout["districts"] = [];
    const cols = Math.max(1, Math.ceil(Math.sqrt(groups.length)));
    const rows = Math.ceil(groups.length / cols), cell = 13;
    const groupNode = new Map<string, string>();
    groups.slice(0, 24).forEach((group, i) => {
        if(nodes.length >= profiles[quality].nodes)return;
        const x = (i % cols - (cols - 1) / 2) * cell, z = (Math.floor(i / cols) - (rows - 1) / 2) * cell, y = (i % 3) * 1.1;
        districts.push({ group: group.name, x, z, y, width: 10, depth: 9 });
        const kinds = Object.entries(group.entity_kinds).filter(([kind]) => !["directory", "repository", "module"].includes(kind)).sort(([a], [b]) => a.localeCompare(b)).slice(0, 6);
        if (!kinds.length)
            kinds.push(["file", group.files]);
        kinds.slice(0,profiles[quality].nodes-nodes.length).forEach(([kind, count], j) => {
            const id = group.id + ":" + kind;
            if (!groupNode.has(group.key))
                groupNode.set(group.key, id);
            nodes.push({ id, label: `${group.name}: ${count} ${kind} entities (derived group)`, kind, shape: form(kind), group: group.name, source: null,
                x: x + (j % 3 - 1) * 2.5, z: z + (Math.floor(j / 3) - .5) * 3, y });
        });
    });
    const edges: SceneEdge[] = links.flatMap((edge, i) => {
        const from = groupNode.get(edge.source), to = groupNode.get(edge.target);
        return from && to && from !== to ? [{ id: `aggregate:${i}`, from, to, kind: edge.kind, method: "derived", provenance: "derived" as const, source: null }] : [];
    }).slice(0, profiles[quality].edges);
    return { nodes, edges, districts, total: nodes.length, width: cols * cell, depth: rows * cell };
}
