# Phase 8 architecture and scope reconciliation

Baseline: `1752e6f1a4bb60c7f2f0d96bf86cb2048c302463`, feature/buildsphere-v3, origin YushBytes/BuildSphere. Only protected unrelated `.taste-skill/`, `tests/test_parser.py`, `web/AGENTS.md` were untracked. Main/V2 references independently checked before implementation. [Phase 7 acceptance](../phase-07/DEVELOPMENT_ACCEPTANCE.md).

Reuse immutable pi_files/BlobStore, existing parsers and graph, CodeMirror 6, Phase 7 bounded exploration, Phase 6 topics/learning and Boom/Qwen explanation/cache/cancellation. Add scoped source navigation/search projections; no new source database, parser, indexing daemon, language server, external service or source execution.

Master Part 8 additionally requires functionality-first grouping, relevant-file ranking, multi-file stories, natural-language search, change-impact context, personalized sequences, findings and external coding-agent prompts. These must be covered explicitly in delivery, rather than reducing the phase to the detailed prompt’s file tree. Natural-language discovery must honestly distinguish deterministic term ranking from semantic embeddings; existing functionality topics supply evidence-backed entry points. Reuse immutable analysis indexing; full incremental evolution belongs to Phase 14. Existing read-only snapshot comparison is retained. Voice synchronization is a documented context boundary only; Phase 9 speech/microphone is prohibited. Optional source annotations remain optional.

[Permanent frontend standard](../../FRONTEND_QUALITY_STANDARD.md) applies. Final visual approval belongs to the owner. External production authentication/private credentials/erasure/deployment remain mandatory deferred gates.
