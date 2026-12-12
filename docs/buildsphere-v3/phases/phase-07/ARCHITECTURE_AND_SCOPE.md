# Phase 7 architecture and scope

The audit below records the pre-implementation baseline. Implemented behavior and final engineering gates are documented in [the report](IMPLEMENTATION_REPORT.md), [acceptance](ACCEPTANCE.md) and [verification evidence](SCREENSHOT_INDEX.md). Final product-owner visual approval remains outstanding.

Historical audit status and owner authorization: Phase 7 brief, 12 December 2026. Baseline and independently verified remote V3 HEAD: `b34f60f3708b23cdd078f76d3d460725a7a37c07`. Main remains `c66413a575650e04e872781b8c5165a35ada732a`; V2 remains `efc68739f46addb65833e4997012ea4c6cd9aabc`.

Protected unrelated files remain `.taste-skill/`, `tests/test_parser.py` and `web/AGENTS.md`; do not edit or stage them or run the protected parser test. No sub-agents are authorized. All external authentication, private credential, erasure and release gates remain open.

## Pre-implementation findings (12 December 2026)

The baseline X-Ray route used tabular controls plus separate graph, code-city and Three.js scene components. It requests up to 2,000 nodes, then independently limits scene visibility to 600, and architecture mode selects component/endpoint/table/dependency entities. Default ordering can privilege documentation/configuration. The separate X-Ray renderer uses basic cube instances and a different scene lifecycle from the refined Observatory. Existing traversal, graph statistics, scoped search, source preview and selection history are reusable; copying Understand Source into this route would not fulfill this phase.

The source graph stores content-derived entity/edge IDs and real directed relationship metadata. Reuse its SQLAlchemy/PostgreSQL/SQLite persistence and authorized analysis boundaries. Phase 6 already provides immutable proof resolution, feature topics, explanatory pathways and local-Qwen jobs with compatible-cache and cancellation behavior. Phase 2/6 renderer geometry/material/label/resource techniques should be reused through a distinct X-Ray spatial presentation rather than another rendering framework.

## Scope reconciliation

The master requires exactly three primary visualization modes: **Product View, Journey View and Architecture View**. Preserve these; organize seven evidence-supported investigative lenses within those modes, rather than adding competing primary modes: architecture, dependencies, source relationships, APIs, persistence, feature context and potential static impact. Hierarchical grouping, aggregate edges, directed paths and bounded reverse reachability must remain deterministic and inspectable. Missing source/relationships are unknown; static paths are not execution traces. Aggregation must retain real member/relationship identities and counts.

Preserve project/version/analysis scope across every query, selection, path, impact result and AI request. Feature links must preserve Phase 6 context. Full code exploration remains Phase 8; voice/streaming remains its own phase; complete incremental evolution remains Phase 14. No new graph database, model download, dependency or migration has been justified by this audit.

## Required verification gates

Capture the existing running X-Ray before changing its visuals. Research and generate labelled original concepts before implementing the user-facing direction. Require 55 primary acceptance criteria with evidence, twelve actual A–L browser journeys, the six specified viewports, matched graphics workloads, true frame intervals separately from CPU callback timing, and a sustained exploration test of at least 15 minutes where feasible. Correct the known citation-range scenario and X-Ray-related layout/cold-render limitations within scope; do not claim immediate worker termination from immediate cancellation feedback.

Final delivery requires all seven hosted jobs on the exact final published V3 commit. This audit establishes no implementation, visual, performance or acceptance passes. The permanent [frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md) applies; final owner approval remains external.

Voice synchronization remains an integration boundary for the voice phase; existing snapshot comparison is preserved without implementing Phase 14 evolution. Failure overlays must represent actual stored findings, not fictional system health. Existing traversal performs a database query per visited node and has no edge/time cap; Phase 7 should add bounded batched traversal without changing older API semantics silently.
