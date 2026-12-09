# BuildSphere 2.0 development progress

## Phase 1 · Product audit and UX architecture · IN PROGRESS

The development branch tracks `origin/feature/buildsphere-v2`. Its starting point is `c66413a575650e04e872781b8c5165a35ada732a`, verified by fetching the YushBytes/BuildSphere origin. The baseline push succeeded.

The first change extends the CI push trigger to this branch. All seven original job definitions stay in the workflow. Compare the workflow diff and verify remote jobs against each pushed SHA.

The home route polls five systems per project across up to six projects every 20 seconds. Delivery lookup errors become empty lists, and unknown running counts can contribute zero to the displayed total. A task-first home can eliminate that fan-out and keep system-specific failures visible at their point of use.

Project X-Ray already reads analysis-scoped nodes, edges, statistics, detail and bounded traversal. Its existing graph and tables provide accessible alternatives to the planned 3D scene. The analyses request currently falls through to the import empty state on error.

## Resume point

Agent control center now starts all eight supported agents through the existing scoped execution API, with domain evidence selectors, declared tools/limits, approved-brief inputs and idempotency. Recorded actions and approvals refresh during execution. Generic run detail now exposes actual persisted dependencies in one query. Its keyboard-accessible map supports selection, zoom and prerequisite inspection. Event display is bounded to the latest 300 events. Seventeen ordered workflow/Copilot tests passed, as did 78 frontend tests, lint, build, Python strict checks and four desktop/mobile map/agent browser checks with WCAG scans. Visual workflow composition remains open.

CI at 0b3a901 passed six jobs and failed four Copilot tests because an earlier API test left the global registry unconfigured. A function-scoped fixture now explicitly installs and restores the Copilot test registry. The unchanged assertions pass when run immediately after the registry-reset tests. The next exact-SHA CI run must verify the full suite.

Local review uses a separate review-20261209.db and shared artifact workspace. Import of the private GitHub URL correctly failed without repository credentials. A bounded archive of actual tracked backend/frontend source at 0b3a901 was then imported and completed analysis. An earlier attempt exposed an environment mismatch with older local workers claiming jobs against a shared database but a different blob root. A fresh database isolated this review without changing old sessions or weakening integrity checks. Review processes are at http://127.0.0.1:3022 and must be refreshed after subsequent builds. No live AI key is configured.


Current milestone verification: 78 frontend tests passed, lint and production build passed, and the complete browser suite passed 23 checks with one intentional mobile keyboard skip. Unchanged WCAG scans cover dark and light themes, Guided and Professional navigation, home, learning, source exploration and the X-Ray node table. The source workspace now lazily loads a read-only CodeMirror editor with language highlighting and Find. Copilot is worker-backed and supports bounded, typed read-only graph search. Streaming and mutation tools remain open.


Copilot now has a typed read-only evidence search plan for questions without a selected source. The worker can select the current project's completed analysis, search bounded graph metadata and retrieve up to three credential-screened excerpts. Citations retain verified paths, hashes and line references. Tests confirm the two provider calls, actual graph matches, withheld credential content and replay after automatic analysis resolution.

The core 1.0.0 SRS benchmark failures were reproduced. Both narratives reference three of seven requirements and score 0.7143 against the unchanged 0.75 threshold. The findings are recorded in BENCHMARK_FINDINGS.md. Dataset and scoring behavior were preserved.

The next milestone moves Copilot generation into project_copilot@1 on the existing worker. Submission persists the turn and workflow together. Worker execution re-authorizes membership, reconstructs bounded source evidence, uses the scoped usage ledger and checks the task fence before writing. Completion hooks settle failed or interrupted requests. The API offers person-scoped cancellation, and generic workflow controls refuse domain-owned cancellation.

Local worker checks cover queued submission, replay, source grounding, cancellation before execution, cancellation during the provider call and provider failure. The relevant architecture/Intelligence set passed 47 tests. Workflow and repository API regression tests passed 24 tests. The frontend has 78 passing tests, including Markdown safety and partial approval coverage. Project overview now exposes an evidence-backed eight-stage journey. Operational totals distinguish unavailable results from zero. A paginated 3D snapshot-change view has been added.

Automated WCAG scans passed for home, learning and source exploration. X-Ray initially failed target-size checks on filter checkboxes. Targets were enlarged and the unchanged scan then passed on desktop and mobile. Secondary-text contrast and mobile shared control sizes were improved. Final combined browser verification and the next push remain pending.

Latest local results are 77 frontend tests, production build, lint, typecheck and the complete browser suite (21 passed, one intentional mobile skip). Six refined home/learning/WebGL checks subsequently passed. Four Copilot cancellation and architecture-guard tests passed after the cancellation changes. The integration suite passed 14 tests.

The broad Python run finished with 1,019 passed, 25 skipped and three Windows sandbox link-creation failures. Re-running those exact three tests outside the sandbox produced two passes and one platform skip. The complete run began before the latest incremental tests were added, so its result is combined with the targeted results above. No protected parser test was run.

The next frontend milestone adds goal selection and hide/resume onboarding, learning topics derived from repository graph nodes, source/dependency links, browser-persisted review progress, extracted-relationship questions and shared Copilot interview prompts. A WebGL renderer now uses Three.js instancing, OrbitControls, bounded input, on-demand rendering, selection, focus, fullscreen and cleanup. Five view options use actual graph inputs. The existing graph, tables and projected city remain accessible alternatives. Markdown answers disable raw HTML and automatic image rendering.

Verification passed the complete browser suite with 21 checks and one intentional mobile keyboard skip. The separate integration suite passed 14 tests. Visual review found overlapping mobile suggestions and an overly tall mobile roadmap. Both were refined and need final screenshot refresh. Copilot response cancellation passed an ownership and late-result regression. Full Python discovery remains running and has reported a failure requiring diagnosis when its output completes.

Snapshot comparison now uses project-authorized snapshots, database joins, aggregate change counts and paginated rows. X-Ray offers before/after selectors and side-by-side source previews. Targeted tests passed for identical snapshots, added/removed files and foreign-project denial. Desktop and mobile comparison checks passed after correcting the test locator to use the controls' accessible roles.

CI on 553fa32 found two architectural regressions. The Copilot API now lives in the workflow integration layer and obtains a metered client through IntelligenceService's designated provider boundary. The unchanged architectural guards and the relevant Intelligence tests pass locally (44 tests). A full local Python suite is in progress and must be collected before claiming verification. These fixes preserve the original test expectations.

Current continuation adds /projects/{id}/code with paginated path-prefix browsing, bounded file tabs, symbol-to-line navigation, X-Ray links and shared contextual Copilot. Source retrieval now uses one shared service for both browser previews and AI grounding. Only verified, bounded, credential-screened excerpts are sent to the provider. The excerpt hash and line are recorded in conversation metadata while source text stays out of saved turn context.

Local verification passed typecheck, lint, production build and two desktop/mobile code workspace checks. The source-grounding regression passes through archive import, analysis, selected symbol lookup and the metered recording provider. The existing source/API tests passed before that regression was added. Full acceptance for Phase 7 still needs syntax highlighting, diff exploration and visual refinement. Phase 4 still needs asynchronous requests, streaming, cancellation and approved action tools.

The next milestone adds the goal-first home, persisted Guided/Professional navigation preference, shared project Copilot and bounded source previews from repository files and X-Ray selection. The operational dashboard moves to /overview. Copilot history is private to each person and project. Requests use unique identifiers to prevent duplicate provider calls and the existing budget ledger. The provider must be configured. Context currently covers project status, latest workflow and quality gate, plus selected analysis/node metadata.

Verification for these changes passed 17 Python API tests, 76 frontend tests, lint, strict checks on changed Python files, mypy, typecheck, production build and four desktop/mobile browser checks for home/project creation and X-Ray. Provider transport in the Copilot test is an isolated recording provider. Live AI, streaming, action tools, full source-grounded answers and the remaining X-Ray modes still require work.

The local review processes from the prior run have exited and need restarting after applying the new migration. The previous Code City SHA passed six CI jobs and failed the real sandbox runtime job with a missing result. A same-SHA retry has been requested.

Reconcile the [existing feature-to-API inventory](../frontend-rebuild/FEATURE_API_MATRIX.md) with the current router and typed client. Complete the Phase 1 audit, map the six user journeys, then implement the frontend against these contracts. Keep the same-origin proxy, project authorization and digest-bound approvals at every entry point.

## Subsequent phases

| Phase | Outcome | Status |
| --- | --- | --- |
| 2 | Frontend shell and design system | IN PROGRESS |
| 3 | AI-first home and onboarding | IN PROGRESS |
| 4 | Context-aware Copilot | IN PROGRESS |
| 5 | Guided lifecycle | IN PROGRESS |
| 6 | Six 3D X-Ray modes | IN PROGRESS |
| 7 | Interactive code workspace | IN PROGRESS |
| 8 | Project learning | IN PROGRESS |
| 9 | Agent execution views | IN PROGRESS |
| 10 | Quality, recovery and health | IN PROGRESS |
| 11 | End-to-end backend integration | IN PROGRESS |
| 12 | Performance, security and journey tests | IN PROGRESS |
| 13 | Local review, final CI and pull request | NOT STARTED |

## Local files

Preserve the untracked parser test, web agent instructions and taste-skill files and the local Python environments. Exclude the protected parser path explicitly when running local pytest discovery.
