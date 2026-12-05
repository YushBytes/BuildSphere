import { describe, expect, it } from "vitest";

import { fixture } from "@/test/utils";

import { parseEventStream } from "./api/sse";
import type { DeliveryCase, Graph, IntelligenceOverview } from "./api/types";
import { blockingReasons } from "./delivery";
import { formatBytes, formatCost, formatDateTime, formatDuration, relativeTime, shortHash } from "./format";
import { filterGraph, layoutGraph } from "./graph-layout";
import { stageState } from "./intelligence";
import { GATE_OUTCOMES, isActive, labelOf, toneOf } from "./status";

describe("status vocabulary", () => {
  it("keeps the five gate outcomes distinct", () => {
    const tones = GATE_OUTCOMES.map(toneOf);
    expect(tones).toEqual(["success", "danger", "warning", "incomplete", "neutral"]);
    expect(new Set(GATE_OUTCOMES.map(labelOf)).size).toBe(5);
    expect(labelOf("PASS")).toBe("PASS");
    expect(labelOf("NOT_APPLICABLE")).toBe("Not applicable");
  });

  it("separates VERIFIED from PARTIALLY_VERIFIED and other outcomes", () => {
    expect(toneOf("VERIFIED")).toBe("success");
    expect(toneOf("PARTIALLY_VERIFIED")).toBe("warning");
    expect(toneOf("FAILED_VERIFICATION")).toBe("danger");
    expect(toneOf("INCOMPLETE_VERIFICATION")).toBe("incomplete");
    expect(labelOf("PARTIALLY_VERIFIED")).toBe("Partially verified");
  });

  it("labels unknown states by their real name and marks active ones", () => {
    expect(labelOf("waiting_approval")).toBe("Waiting approval");
    expect(toneOf("something_new")).toBe("neutral");
    expect(isActive("running")).toBe(true);
    expect(isActive("succeeded")).toBe(false);
  });
});

describe("formatting", () => {
  it("formats deterministically", () => {
    expect(shortHash("abcdef0123456789abcdef")).toBe("abcdef012345");
    expect(formatDateTime("2026-12-05T15:42:05.219770")).toBe("2026-12-05 15:42 UTC");
    expect(formatDateTime(null)).toBe("—");
    expect(relativeTime("2026-12-05T10:00:00Z", new Date("2026-12-05T12:00:00Z"))).toBe("2 hours ago");
    expect(relativeTime("2026-12-05T11:59:50Z", new Date("2026-12-05T12:00:00Z"))).toBe("just now");
    expect(formatDuration(850)).toBe("850 ms");
    expect(formatDuration(65_000)).toBe("1 min 5 s");
    expect(formatBytes(2048)).toBe("2.0 KiB");
    expect(formatCost(null)).toBe("Unknown");
    expect(formatCost(1_500_000)).toBe("$1.50");
  });
});

describe("Engineering Brief stages", () => {
  it("derives every stage from the backend overview", () => {
    const o = fixture<IntelligenceOverview>("intelligence_overview");
    expect(stageState("idea", o)).toEqual({ status: "completed", label: "Revision 1" });
    expect(stageState("requirements", o).status).toBe("succeeded");
    expect(stageState("clarifications", o).status).toBe("completed");
    expect(stageState("brief", o)).toMatchObject({ status: "awaiting_approval" });
  });

  it("shows blocking questions, staleness and missing artifacts honestly", () => {
    const empty = fixture<IntelligenceOverview>("intelligence_overview_empty");
    expect(stageState("idea", empty).status).toBe("pending");
    expect(stageState("srs", empty)).toEqual({ status: "pending", label: "Not generated" });
    const o = fixture<IntelligenceOverview>("intelligence_overview");
    o.clarifications = { open: 2, open_blocking: 1, answered: 0, dismissed: 0 };
    expect(stageState("clarifications", o).status).toBe("blocked");
    (o.artifacts.srs as Record<string, unknown>).stale = true;
    expect(stageState("srs", o).status).toBe("stale");
    (o.artifacts.specification as Record<string, unknown>).decision = "approved";
    expect(stageState("brief", o).status).toBe("approved");
  });
});

describe("Project X-Ray layout", () => {
  it("lays out only the real nodes and edges, deterministically", () => {
    const g = fixture<Graph>("graph");
    const a = layoutGraph(g.nodes, g.edges);
    const b = layoutGraph([...g.nodes].reverse(), [...g.edges].reverse());
    expect(a.nodes).toHaveLength(g.nodes.length);
    expect(a.edges.length).toBe(g.edges.length);
    expect(a.nodes.map((n) => [n.node.id, n.x, n.y]).sort()).toEqual(b.nodes.map((n) => [n.node.id, n.x, n.y]).sort());
    const ids = new Set(g.nodes.map((n) => n.id));
    expect(a.edges.every((e) => ids.has(e.edge.source) && ids.has(e.edge.target))).toBe(true);
  });

  it("drops edges whose ends are filtered out and never invents nodes", () => {
    const g = fixture<Graph>("graph");
    const f = filterGraph(g.nodes, g.edges, { kinds: new Set(["file"]), edgeKinds: new Set(Object.keys(g.statistics.edges_by_kind)), search: "" });
    expect(f.nodes.every((n) => n.kind === "file")).toBe(true);
    const ids = new Set(f.nodes.map((n) => n.id));
    expect(f.edges.every((e) => ids.has(e.source) && ids.has(e.target))).toBe(true);
    const searched = filterGraph(g.nodes, g.edges, { kinds: new Set(g.nodes.map((n) => n.kind)), edgeKinds: new Set(), search: "orders" });
    expect(searched.nodes.length).toBeGreaterThan(0);
    expect(searched.nodes.every((n) => `${n.name} ${n.path}`.toLowerCase().includes("orders"))).toBe(true);
    expect(searched.edges).toEqual([]);
  });
});

describe("run events", () => {
  it("parses the backend's real SSE stream in order", () => {
    const raw = fixture<{ body: string }>("run_events_raw");
    const events = parseEventStream(raw.body);
    expect(events[0]).toMatchObject({ seq: 1, type: "RUN_CREATED" });
    expect(events.map((e) => e.seq)).toEqual([...events.map((e) => e.seq)].sort((x, y) => x - y));
    expect(events.some((e) => e.type === "TASK_SUCCEEDED")).toBe(true);
  });
});

describe("delivery blocking reasons", () => {
  it("explains a rejected delivery from recorded eligibility", () => {
    const c = fixture<DeliveryCase>("delivery_case");
    expect(blockingReasons(c)).toEqual([]);
    c.eligibility.problems = [{ code: "QUALITY_GATE_NOT_PASSED", message: "The quality gate is FAIL; delivery is blocked." }];
    c.failure_code = "QUALITY_GATE_NOT_PASSED";
    c.failure_message = "Delivery is not eligible";
    expect(blockingReasons(c)).toEqual(["The quality gate is FAIL; delivery is blocked. (QUALITY_GATE_NOT_PASSED)"]);
    c.eligibility.problems = [];
    c.failure_code = "STALE_TARGET";
    c.failure_message = "The target branch moved after approval";
    expect(blockingReasons(c)).toEqual(["The target branch moved after approval (STALE_TARGET)"]);
  });
});
