import { describe, it, expect } from "vitest";
import { layoutXray, layoutBoundaries } from "./xray-layout";
import type { GraphNode, GraphEdge } from "./api/types";
const nodes: GraphNode[] = Array.from({ length: 250 }, (_, i) => ({ id: `n${i}`, name: `f${i}`, kind: i % 2 ? "function" : "endpoint", path: "app.py", line_start: i + 1, line_end: i + 1, attrs: {} }));
const edges: GraphEdge[] = [{ id: "actual", source: "n249", target: "n0", kind: "CALLS", evidence: { method: "python_ast", path: "app.py", line: 250 } }];
describe("X-Ray semantic layout", () => {
    it("keeps selected source visible within quality budgets and preserves actual edge direction", () => {
        for (const quality of ["cinematic", "balanced", "compatibility"] as const) {
            const result = layoutXray(nodes, edges, "Architecture", quality, "n249");
            expect(result.nodes.some(n => n.id === "n249")).toBe(true);
            expect(result.nodes.length).toBeLessThanOrEqual(quality === "cinematic" ? 200 : quality === "balanced" ? 140 : 80);
            for (const edge of result.edges) {
                expect(edge.from).toBe("n249");
                expect(edge.to).toBe("n0");
                expect(edge.kind).toBe("CALLS");
            }
            expect(result).toEqual(layoutXray([...nodes].reverse(), edges, "Architecture", quality, "n249"));
        }
    });
    it("groups source counts without manufacturing individual entity identities or self edges", () => {
        const group = { id: "group:a", key: "dir:a", name: "a", kind: "directory_group", prefix: "a/", files: 5000, bytes: 10, entity_kinds: { file: 5000, function: 8000 }, basis: "Derived source paths" };
        const result = layoutBoundaries([group], [{ source: "dir:a", target: "dir:a", kind: "CALLS", count: 99 }], "balanced");
        expect(result.nodes).toHaveLength(2);
        expect(result.nodes.every(n => n.id.startsWith("group:") && n.source === null)).toBe(true);
        expect(result.edges).toHaveLength(0);
    });
});
