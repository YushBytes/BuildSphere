# Next-session handoff

Read [master specification](MASTER_PRODUCT_SPECIFICATION.md), [roadmap/phase gates](IMPLEMENTATION_ROADMAP.md), [completion report](phases/phase-00/COMPLETION_REPORT.md), [baseline](phases/phase-00/BASELINE_TEST_REPORT.md), [traceability](phases/phase-00/REQUIREMENTS_TRACEABILITY_MATRIX.md), [decisions](DESIGN_DECISIONS.md) and [Phase 1 prerequisites](phases/phase-00/PHASE_01_PREREQUISITES.md).

Original branch V2 `efc68739f46addb65833e4997012ea4c6cd9aabc`; main `c66413a575650e04e872781b8c5165a35ada732a`; authorized V3 branch `feature/buildsphere-v3`. Check actual refs/status before new work. Original untracked `.taste-skill/`, `tests/test_parser.py`, `web/AGENTS.md` must remain preserved. Never collect/execute parser; preserve `.venv312` and web/AGENTS; no automatic stash, reset, cleanup, main/V2 push or merge. Current audit helpers/raw logs/databases are ignored under outputs/phase00-audit; only sanitized evidence belongs in docs.

Phase 0 audit code was not a feature implementation. Review unresolved local/runtime/dependency/CI limitations in the final report. No external AI was called; no new model or package was installed; no public deployment occurred. Recheck available disk/RAM and service ports before any later local work. Temporary audit services should be stopped, with cleanup recorded in runtime evidence.

**STOP before Phase 1.** The owner and ChatGPT must review Phase 0 and approve the next specification, then provide a phase-specific implementation prompt. Planning recommendations are not permission to code. Do not silently treat 16 approved product parts as approval of specific dependency or schema choices.

## Final verification disposition

Full safe Python suite 1055 passed / 3 Windows permission failures / 9 skipped; focused recheck 2 passed / 1 host-symlink skip. Frontend 94 passed; selected Edge E2E 13 passed / 1 skip; eight real screenshots and 43 proxy responses with no page exceptions. Protected 10985 hashes unchanged. Phase 0 remains PARTIAL / awaiting review. See completion and publication evidence for final Git/CI state; do not start Phase 1.

## Published checkpoint

`de6a7bcae42efe01819e57a9341f970dcc00a6b6` is pushed and remote-matched on feature/buildsphere-v3; tracking 0/0; exact-SHA CI query returned 0 runs because no V3 push trigger matches. The following verification-record commit is final-attested in chat. Source/main/V2 and original user files remain unchanged. Read [publication evidence](phases/phase-00/evidence/publication-checkpoint.json) and the final A–Q report; owner approval remains pending.

## Mandatory frontend quality supplement

Read the [Frontend Quality Standard](FRONTEND_QUALITY_STANDARD.md) and [Phase 0 skill/graphics audit](phases/phase-00/FRONTEND_QUALITY_AUDIT.md). The standard applies to all 18 phases. Every future user-facing phase must link it and complete its own [acceptance checklist](phases/FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md), with relevant research and truthful skill usage before implementation, real backend/AI data, browser/screenshots/interaction/responsive/accessibility evidence, measured graphical performance and owner visual approval. Initial traceability IDs remain unchanged; 24 `BS3-FQ-*` rows bring the matrix to 506. This supplement introduced documentation only, and does not authorize Phase 1 or frontend implementation.
