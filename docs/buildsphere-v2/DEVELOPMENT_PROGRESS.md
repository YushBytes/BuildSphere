# BuildSphere 2.0 progress and handoff

## Branch and protections

Develop only on feature/buildsphere-v2, tracking verified YushBytes/BuildSphere origin. Local main and freshly fetched origin/main remain c66413a575650e04e872781b8c5165a35ada732a. Preserve tests/test_parser.py, web/AGENTS.md, .venv312, .taste-skill and unrelated files. Never run the protected parser, force-push, merge, delete the branch, clean destructively or deploy.

## Verified milestone and final review commit

All seven jobs passed at c8bb52731ca597cabef07064ead9f4a9768dc41e: https://github.com/YushBytes/BuildSphere/actions/runs/48278612615. The preceding 1e27835 job timeout is retained in CI_VERIFICATION_LOG.md; the complete database job now has 40 minutes without removing any tests. The final review commit adds compact city districts, architecture-first large graphs, objective-specific guidance, a product tour, recorded timeline, a verified local launcher and completed review documentation. Its own SHA, push and exact CI must be verified before final handoff. The final PR description and chat handoff record that observed result; this file does not predict a future CI conclusion.

Latest local acceptance: 1,042 backend tests passed, 25 environment/opt-in skips, one dependency deprecation warning; the protected parser and separately managed cross-system directory were explicitly excluded. All cross-system and real-runtime checks also passed in c8bb527 CI. Frontend: 94 unit/component/integration tests, lint/types/build, and 48 desktop/mobile browser checks passed with two intentional mobile skips. Laptop/tablet, light/dark, Guided/Professional, tours, source/learning, diagrams, private streaming, approvals and error states are covered at the scopes in TEST_COVERAGE_MATRIX.md.

Actual local review imported 495 tracked source files at c8bb527. Comparing the earlier immutable 0b3a901 dataset found 19 added/30 modified files and 160 added/74 removed extracted relationships. All six 3D modes, highlighted source windows, relationship links, scoped graph queries and durable decision revisions passed with zero page errors or failed requests. This dataset is a committed source snapshot, distinct from the current application's UI revision. See REAL_REVISION_VERIFICATION.json.

## Provider authorization

The user authorized two total Gemini attempts under a 16,000-token cap. Both succeeded, reporting 3,331 tokens combined. Authoritative source line numbers improved the second check. The allowance is exhausted: do not make another provider call automatically. Both organization/project budgets remain bounded. Monetary cost is unknown because pricing is unconfigured. The tracked review launcher disables dotenv and AI, never reads the existing key, and preserves genuine saved answers. The new provider streaming path has SDK-double and real private-SSE evidence, not another live model test.

## Local review

Website http://127.0.0.1:3022, API health http://127.0.0.1:8022/health, preserved SQLite review-20261209.db and local worker. PowerShell 7: `pwsh -NoProfile -File .\scripts\start_buildsphere_v2_review.ps1 -Restart`. The launcher verifies ownership before stopping recorded services, keeps data, binds loopback and records application SHA/dirty state. Runtime metadata/logs are ignored under outputs/v2-local-review. Keep older unrelated workers and user files intact. See LOCAL_STARTUP_GUIDE.md.

## Thirteen workstreams

| Phase | Delivered implementation and evidence | Classification / gate |
| --- | --- | --- |
| 1 | Product/UX audit, reference research, contracts and roadmap | COMPLETED AND VERIFIED |
| 2 | Shared shell/design system, responsive objective navigation and themes | COMPLETED AND VERIFIED locally; final-head CI required |
| 3 | Goal-first home, actual archive attachment, onboarding and tour | COMPLETED AND VERIFIED locally; final-head CI required |
| 4 | Private grounded metered Copilot, checked streaming and confirmed review actions | IMPLEMENTED, EXTERNAL CONFIGURATION REQUIRED for further live use |
| 5 | Branching journey, recorded timeline, shared decision revisions and memory | COMPLETED AND VERIFIED at bounded scopes |
| 6 | Six static evidence-derived 3D modes, history, controls, scope and fallback | COMPLETED AND VERIFIED locally; no runtime-trace/GPU certification |
| 7 | Compatible readonly source editor, navigation, Find and bounded diffs | COMPLETED AND VERIFIED at documented bounds |
| 8 | Roadmap, quizzes, progress, presentation and interview prompts | IMPLEMENTED, EXTERNAL CONFIGURATION REQUIRED for live AI dialogue |
| 9 | Scoped agents, recorded DAG/events and supported review builder | COMPLETED AND VERIFIED for supported read-only composition; arbitrary workflows unsupported |
| 10 | Existing quality, recovery, delivery and honest health preserved | COMPLETED AND VERIFIED in integration/runtime CI; external services need configuration |
| 11 | Additive models/migrations, source/evolution/journal APIs and authorization | COMPLETED AND VERIFIED at c8bb527 |
| 12 | Full regression, browser, security and bounded scale acceptance | COMPLETED AND VERIFIED at recorded scopes; final-head CI required |
| 13 | Documentation, safe startup, main comparison, final push/CI and draft PR | Final review gate: verify final SHA, create draft PR, retain services and await personal review |

## Known limits and final gate

Do not say every requested capability is fully complete. FEATURE_MATRIX.md classifies all 20 modules and 15 enhancements. Read-only debugging depth and instrumented runtime call tracing remain partial. Full-file Git patch export, semantic rename tracking, unrestricted model mutation, arbitrary workflow authoring, cross-device learning sync and production GPU/load certification are unsupported. Existing benchmark narrative traceability failures remain visible without rubric changes.

Before ending development: commit/push only intended files; verify upstream equals the final SHA and all seven jobs pass for that SHA; inspect the latest local application and main comparison; create the requested draft PR into main. Do not merge, deploy or delete the branch. Then wait for personal review and explicit merge authorization. A new implementation edit after final verification requires a new tested commit and exact-head CI.

## Post-review graph coverage correction

The a55b954 push passed all seven jobs, but final real-data audit found that the general 2,000-node page omitted all 79 database tables. Architecture now requests its component/endpoint/table/dependency scope before limits. Node/relationship filters also reach the server, and code-symbol queries scope to the selected path before limits. The actual check loaded all 343 architecture nodes, all 79 tables and 15 file-scoped nodes including query_nodes, with no browser errors and provider usage still two. See ARCHITECTURE_SCOPE_VERIFICATION.json. The full frontend check passed 94 tests and 48 browser checks after the dedicated layer/file change, followed by eight focused browser checks after filter wiring. This follow-up supersedes a55b954 as final application head; verify the new exact SHA in the PR and CI before handoff.

## Premium interface refresh in progress — 9 December 2026

User requested a substantial visual redesign using React Bits, MotionSites and 21st.dev. Work remains on feature/buildsphere-v2. INTERFACE_REFRESH.md records the visual system, downloaded assets/licenses and component references. Home, shared navigation/tokens/headers, Copilot hierarchy and onboarding have changed. New browser regressions exercise disclosure, keyboard submission and real evidence counts. The first browser run exposed a too-small adjacent View all target; its hit area was increased without changing WCAG checks. Final browser results, exact commit and CI will be recorded in the PR and persistent local handoff. No additional live model requests, deployment, merge or main changes are authorized by this milestone.

The refresh local acceptance is complete: 94 frontend tests, 52 browser checks plus two intentional skips, six actual-data responsive/theme/WCAG passes, real identity recovery and bundle scan. Updated screenshots and downloaded asset licenses accompany the implementation. Final exact-SHA GitHub checks remain a required handoff gate; the draft PR and outputs/v2-local-review/FINAL_HANDOFF.md will carry their terminal outcomes. The independent marketing-layout gate is not asserted as passed; its scope and findings are documented in INTERFACE_REFRESH.md.

## Accessibility completion and release artifact — 9 December 2026

The final interface follow-up adds visible composer labeling, normalized Markdown answer headings, explicit graph focus outlines and mobile account/navigation targets of at least 44px. All 94 frontend tests, strict lint/types/build, the bundle scan, the full 52-pass/two-skip browser suite and six real-data responsive/WCAG checks passed again. The original design checker ended GATE: OPEN 38; every recorded open consistency finding and scope is retained in INTERFACE_DESIGN_GATE.json, with no waivers or checker modifications. The final app fixes are separately covered by browser regressions.

A pinned, non-root standalone frontend container and allowlisted build context are being validated locally; WEB_RELEASE_PACKAGING.md documents its separate liveness and release-configuration boundaries. The existing Docker CI job gains image build and read-only container smoke steps without removing any previous check. Final exact-SHA evidence belongs in the draft PR and persistent local handoff. Production credentials, infrastructure and live AI remain external prerequisites. Nothing is deployed or merged.

The standalone web image built successfully locally and passed its no-host-port, non-root, read-only smoke check: environment files excluded, production identity refused, headers correct, 14 browser assets and exact font served, runtime test key absent from HTML/assets. The final Dockerfile is pinned to the verified official Node manifest and includes third-party license notices. The next exact-SHA CI run repeats this check alongside every existing job; no deployment occurred.

## Concurrent probe lifecycle correction

Push CI for f004bd6 reported one 404 among 400 cold read requests while the same PR workload passed. Inspection matched FastAPI's documented included-router cache race when multiple TestClient event loops share one app: https://github.com/fastapi/fastapi/issues/15974. The performance harness now runs one TestClient lifespan/event loop with the original concurrent caller threads, matching a normal ASGI worker. Request counts, error accounting, workload mix and zero-error gate are unchanged; no warm-up retry or ignored 404 was added. A regression rejects the previous multiple-lifespan implementation, proves requests overlap and verifies missing routes still count as errors. Disposable PostgreSQL and SQLite runs completed every workload with zero errors and preserved the reservation limit. See PERFORMANCE_HARNESS_VERIFICATION.json. The original uniqueness-collision logs were handled retries; the failing result was the cold read 404, not an artifact registration failure.

The final theme audit corrected the configured sign-in button's one hardcoded foreground to the shared contrast token. Dark/light configured sign-in, absence of development identity controls and accessibility are now included in the full 54-pass/two-skip browser suite. The production image was rebuilt and its isolated smoke passed again. This adds no live OIDC or model call. Final CI must verify the new exact commit; keep main and protected files preserved, with no deployment or merge.
