import { describe, expect, it } from "vitest";
import { frameDistance, relationshipStyle, layoutScene, sceneFromGraph } from "./scene";

const scope = { project: "project-1", version: "archive-1", analysis: "analysis-1" };
const entities = Array.from({ length: 185 }, (_, i) => ({
  id: `node-${String(i).padStart(3, "0")}`,
  name: `Entity ${i}`,
  path: `district-${i % 4}/module-${i}.py`,
  kind: i % 2 ? "endpoint" : "file",
}));
const data = {
  version_id: scope.version, analysis_id: scope.analysis, truncated: true, entities,
  relationships: [
    { id: "verified", source_id: "node-184", target_id: "node-179", kind: "CALLS", method: "python_ast", path: "district-0/module-184.py", line: 20 },
    { id: "heuristic", source_id: "node-178", target_id: "node-184", kind: "REFERENCES", method: "heuristic_regex" },
  ],
};

describe("semantic observatory", () => {
  it("represents structured language declarations as symbols while preserving their actual kind", () => {
    const kinds=["interface","enum","type","constant","variable"];
    const declarations=kinds.map(kind=>({id:kind,name:kind,kind,path:"source.ts",line:1}));
    const scene=sceneFromGraph({...data,entities:declarations,relationships:[]},scope)!;
    expect(scene.nodes.map(node=>({kind:node.kind,shape:node.shape}))).toEqual(kinds.map(kind=>({kind,shape:"symbol"})));
  });

  it("rejects stale scope, duplicate identities, oversize inputs, and dangling relationships", () => {
    expect(sceneFromGraph({ ...data, version_id: "other" }, scope)).toBeNull();
    expect(sceneFromGraph({ ...data, entities: [...entities, entities[0]] }, scope)).toBeNull();
    expect(sceneFromGraph({ ...data, entities: Array(201).fill(entities[0]) }, scope)).toBeNull();
    expect(sceneFromGraph({ ...data, entities: entities.slice(0, 8) }, scope)).toBeNull();
  });

  it("keeps exact relationship direction and extraction provenance", () => {
    const scene = sceneFromGraph(data, scope)!;
    expect(scene.edges).toMatchObject([
      { from: "node-184", to: "node-179", provenance: "static", source: { line: 20 } },
      { from: "node-178", to: "node-184", provenance: "heuristic", source: null },
    ]);
    expect(scene.truncated).toBe(true);
  });

  it("preserves the selected neighborhood within the profile budget with disjoint placements", () => {
    const scene = sceneFromGraph(data, scope)!;
    const overview = layoutScene(scene, "node-184", "overview", "compatibility");
    expect(overview.nodes).toHaveLength(80);
    expect(new Set(overview.nodes.map(node => `${node.x}/${node.z}`)).size).toBe(80);
    expect(overview.edges).toHaveLength(2);
    const detail = layoutScene(scene, "node-184", "connections", "cinematic");
    expect(detail.nodes.map(node => node.id).sort()).toEqual(["node-178", "node-179", "node-184"]);
    expect(layoutScene({ ...scene, nodes: [...scene.nodes].reverse() }, "node-184", "connections", "cinematic")).toEqual(detail);
  });
});


describe("observatory visual grammar and framing", () => {
  it("uses patterns as well as colors for actual relationship types", () => {
    expect(relationshipStyle("CALLS").pattern).toBe("solid");
    expect(relationshipStyle("IMPORTS").pattern).toBe("dashed");
    expect(relationshipStyle("CONTAINS").pattern).toBe("dotted");
    expect(relationshipStyle("FUTURE_KIND").label).toBe("FUTURE_KIND");
  });
  it("fits the same bounds farther away on narrow screens and scales with scene radius", () => {
    expect(frameDistance(10,.5,43)).toBeGreaterThan(frameDistance(10,2,43));
    expect(frameDistance(20,1,43)).toBeCloseTo(frameDistance(10,1,43)*2);
    expect(Number.isFinite(frameDistance(10,0,43))).toBe(true);
  });
});
