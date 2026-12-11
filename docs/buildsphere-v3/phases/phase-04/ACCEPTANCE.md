# Phase 4 acceptance record

11 December 2026. PASS below is scoped engineering acceptance supported by the linked evidence. It does not approve the design for the owner, verify deferred external authentication or authorize Phase 5. Delivery criterion 27 remains pending until the final published commit's seven CI jobs conclude successfully; the final delivery receipt must identify that exact SHA/run.

| # | Criterion | Status | Evidence and limits |
|---:|---|---|---|
| 1 | Premium original homepage | PASS — engineering | [Desktop/mobile runtime index](SCREENSHOT_INDEX.md), original composition and bounded source map. Owner approval outstanding. |
| 2 | BuildSphere visual identity | PASS | Existing teal/graphite, typography and Observatory preserved; [design research](DESIGN_AND_RESEARCH.md). |
| 3 | Functional authenticated workspace | PASS — local scope | Existing authorized session boundary and signed OIDC regressions; runtime explicitly uses unverified development identity. External authentication remains unverified. |
| 4 | Genuine authorized collection | PASS | Actual API/worker-backed local records; signed cross-tenant tests and runtime403. |
| 5 | Accurate metadata | PASS | Snapshot/language/version fields, unknown labels and persisted edit verified. |
| 6 | Meaningful summaries | PASS | SQL-derived collection counts; filtered result total distinguished; no invented metrics. |
| 7 | Search | PASS | Real server name/description search, wildcard escaping, runtime search/no-results/mobile. |
| 8 | Sort/filter | PASS | SQL activity/name/updated/recent, analyzed language, analysis and archive filters; tests and runtime. |
| 9 | Bounded retrieval | PASS | Default12/max50; [query/payload benchmarks](PERFORMANCE_AND_ACCESSIBILITY.md). |
| 10 | Resume work | PASS | Per-user monotonic persistent visits; actual earlier source version reopens correctly. |
| 11 | Lifecycle | PASS | Actual queued/running/completed/failed run states and existing retry flow; no fake percentages. |
| 12 | Management operations | PASS | Create, open, rename/description, archive/restore; persisted through real API. |
| 13 | Safe destructive action | PASS | Explicit archive confirmation, retained-resource explanation and owner/admin boundary. Permanent erasure is not claimed. |
| 14 | Unified navigation | PASS | Existing sections, project context, bounded pickers, desktop/mobile navigation and focus restoration. |
| 15 | Project workspace entry | PASS | Authorized source/version/run context and functional existing tool destinations. |
| 16 | Genuine intelligence | PASS | Actual local Qwen source answer/citation; existing Copilot reused behind explicit submission. |
| 17 | Model unavailable | PASS | Real adapter unavailable response, disabled source action, usable homepage. Test-only fault does not stop the owner's model daemon. |
| 18 | Isolation | PASS | Signed OIDC authorization tests and real browser project/workspace403. |
| 19 | Responsive experience | PASS — engineering | Six runtime sizes, no document overflow; mobile search and menu. Owner review outstanding. |
| 20 | Accessibility/reduced motion | PASS — scoped | Zero desktop/mobile axe violations, keyboard regression, Escape/focus return, reduced-motion and source-list fallback. Not exhaustive manual screen-reader certification. |
| 21 | Empty/loading/error | PASS | Real new-user empty state, no-results, delayed query skeleton,503/retry, denied and unknown-source states. |
| 22 | Preserve Phase1–3 | PASS — local regression |112 frontend tests,58 browser tests plus2 existing mobile skips; sign-in contrast assertions retained. Full hosted suites required by27. |
| 23 | Local/free-first | PASS | Real local API/SQLite/worker/Ollama; no paid dependency or provider configuration. |
| 24 | Performance verification | PASS — measured scope | [Report](PERFORMANCE_AND_ACCESSIBILITY.md); fixed initial layout shift, constant query count; no production percentile/FPS claim. |
| 25 | Automated/browser regression | PASS — local | [Test report](TEST_REPORT.md), fixture regression and separate real-backend journey. |
| 26 | Runtime evidence | PASS — files prepared |40 actual screenshots and walkthrough indexed; publication verified under27. Concept clearly separate. |
| 27 | Exact-commit GitHub delivery | BLOCKED — pending final CI | Final SHA/remote/all-seven-job receipt required after publication; do not substitute baseline CI. |
| 28 | No Phase5 implementation | PASS | Expanded import/acquisition deferred; existing tools reused, no Phase5 authorization. |

## Additional master Part 2 criteria

| ID | Criterion | Status | Scope/evidence |
|---|---|---|---|
| X01 | Universal input and supported types | PASS — classification | GitHub, website/API URL, structural JSON OpenAPI/Swagger and intent; deterministic tests and actual browser recognition. Expanded acquisition remains future scope. |
| X02 | Deterministic before AI | PASS | Classification performs no fetch/inference; intent prefill requires explicit Ask Copilot. |
| X03 | Optional objectives/no compulsory wizard | PASS — reused | Existing optional project guide goals/hide preference and tour preserved; no forced new wizard. Goals remain browser-local. |
| X04 | Evidence-backed next actions | PASS | Actual source state, resume destination, run review and contextual tool links. No fabricated AI recommendations. |
| X05 | Version management | PASS — existing foundation | Immutable source selector, persisted version URL/resume and existing comparison tools preserved. |
| X06 | Duplicate detection | PASS — scoped | Canonical GitHub URLs compared against up to five authorized current-workspace snapshots; regression covers cross-workspace exclusion. No cross-account duplicate disclosure. |
| X07 | Persistent/resumable analysis | PASS — existing engine | Genuine worker lifecycle and failed-run Resume exercised. Recovery state machine unchanged. |
| X08 | Account ownership | PASS | Existing membership/current-user dependencies and strict extra-field rejection. |
| X09 | Contextual global AI | PASS — reuse | Existing project guide/Copilot preserved and prefilled; actual local source AI separately verified. No automatic inference. |
| X10 | No automatic microphone/fake activity | PASS | No microphone activation introduced; source/workflow/audit facts only. |
| X11 | Permanent project-data deletion | BLOCKED — scope reconciliation | Archive/restore delivered per current prompt. Physical erasure/retention policy is not complete; explicitly recorded in [limitations](REMAINING_LIMITATIONS.md). |
| X12 | External authentication verification | BLOCKED — owner-deferred release requirement | [Mandatory release gate](../../PRE_PRODUCTION_RELEASE_CHECKLIST.md), not waived and not a local-development progression blocker. |
| X13 | Product-owner visual/functional approval | BLOCKED — external approval | Actual evidence prepared; only the product owner can approve. |
| X14 | Four primary homepage objectives | BLOCKED — expanded workflow execution deferred | Understand project opens the existing source tools. Website/API inputs are recognized honestly without acquisition. Expanded website/backend testing and application-preview execution belong to their later authorized phases; they are not claimed as completed Phase4 functionality. Optional guidance is reused rather than mislabeling unsupported execution as available. |

Engineering readiness before final hosted CI: REQUIRES ADDITIONAL PHASE 4 CORRECTIONS until criterion27 is verified. Once that exact-commit gate passes, the implementation is ready for product-owner review within the explicitly documented local-development and archive/retention scope; external criteria remain open.
