# BuildSphere 2.0 development progress

## Branch and protections

Develop only on feature/buildsphere-v2, tracking the verified YushBytes/BuildSphere origin. The main baseline is c66413a575650e04e872781b8c5165a35ada732a. Preserve tests/test_parser.py, web/AGENTS.md, .venv312, .taste-skill and unrelated files. Never run the protected parser test, force-push, merge, delete the branch or deploy.

## Resume point

The last pushed commit is 1e278359fd7ebed330392fb56ab54375aa2b167f. CI run 48241790766 passed six jobs and the PostgreSQL suite but timed out at the 20-minute job limit while running SQLite. It is not all-green. The next milestone increases only that job allowance to 40 minutes, retaining both complete suites and every other check.

Current uncommitted work adds a shared append-only decision journal with audited UUID replay, preserved revisions, tenant/evidence isolation and one-successor enforcement; opt-in bounded project memory; highlighted bounded source-window comparison; compatible-analysis extracted relationship changes; server-backed whole-analysis and literal directory graph search; adjustable 3D detail; directory breadcrumbs and component selection history. Current checks: 79 backend regressions, 88 frontend tests, mypy across 184 source files, strict lint and format checks, production build, and 44 browser checks with two documented mobile skips. SQLite migration upgrade/drift/downgrade/re-upgrade passed. Final UI review fixes are undergoing their targeted browser check. Push this milestone, verify all seven jobs on its exact SHA, then refresh actual local source acceptance and draft PR readiness.

Implemented foundations include goal-first home, Guided/Professional navigation, resumable onboarding, contextual private worker-backed Copilot, typed read-only evidence search, source citations, cancellation, readonly syntax editor and Find, source tabs and symbols, eight-stage project journey, graph-derived learning and quizzes, five graph-based WebGL views and paginated 3D snapshot changes, source comparisons, scoped agent launches and recorded dependency maps. Existing approval and security boundaries remain in place.

Real repository acceptance used 476 tracked source files (3,472,648 bytes) at 0b3a901. Analysis recorded 3,718 nodes and 7,467 relationships. Five graph-based 3D modes, code workspace and learning passed using the actual API and worker, with no browser errors. A real composed review completed inventory, structure and report while skipping the unselected risk check.

The user explicitly authorized one live Gemini Copilot verification with a two-request, 16,000-token cap. Both organization and project enforce those limits. Both approved provider attempts succeeded on gemini-2.5-flash. The first exposed imprecise model line counts; authoritative source-line prefixes were added, and the second returned accurate source ranges with a bounded evidence-window citation. Aggregate reported tokens are recorded in LIVE_COPILOT_VERIFICATION.json. The two-request allowance is exhausted; make no further automatic provider calls. Pricing is unconfigured, so cost is unknown rather than zero. Credentials exist only in server/worker environments and are not committed. Initial automatic approval rejection was resolved by the user's explicit authorization. The first submission failed before a provider call because organization budget configuration was missing; the same approved cap was then applied at both scopes. Do not make further automatic provider calls for this verification.

Local review is http://127.0.0.1:3022, API 8022, isolated review-20261209.db. Review-owned process IDs, identity and scripts are under ignored outputs/v2-local-review. Restart only those known processes after a new build. The launch script defaults to AI disabled; -LiveGemini enables the authorized existing integration under the saved caps. Older worker sessions use a different database and must not be repurposed. No deployment was performed.

Verification: 88 frontend tests, strict lint/types and production build passed. The full browser suite passed 44 checks with two intentional skips, including desktop, mobile and intermediate viewport checks. The latest targeted backend set passed 79 regressions. Streaming checks previously passed 48 provider/metering/privacy tests and 27 additional regressions. All seven CI jobs passed at 34e60f3; 1e27835 has the documented full-job timeout and the next milestone requires its own exact-SHA CI verification. Synthetic import measurements and prior broad Python results are retained in the linked verification records.

## Remaining acceptance

The shared decision journal, opt-in AI memory, bounded source diffs and extracted relationship evolution are implemented. Arbitrary code-mutating Copilot tools, full-file Git patch generation, semantic rename/evolution matching and runtime tracing are outside the current supported capability set. The current contextual action creates only a confirmed read-only evidence review. The composer deliberately accepts supported read-only review checks; arbitrary custom workflows are unsupported. Complete actual two-revision acceptance, refresh product-to-API documentation, then prepare the comprehensive main comparison and draft PR with explicit capability limits. Do not present all 13 phases as complete yet. Two existing SRS benchmark traceability failures were reproduced with original thresholds; see BENCHMARK_FINDINGS.md.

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
| 13 | Local review, final CI and pull request | IN PROGRESS |

## Local files

Preserve the untracked parser test, web agent instructions and taste-skill files and the local Python environments. Exclude the protected parser path explicitly when running local pytest discovery.
