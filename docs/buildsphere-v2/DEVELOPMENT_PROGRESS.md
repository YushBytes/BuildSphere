# BuildSphere 2.0 development progress

## Branch and protections

Develop only on feature/buildsphere-v2, tracking the verified YushBytes/BuildSphere origin. The main baseline is c66413a575650e04e872781b8c5165a35ada732a. Preserve tests/test_parser.py, web/AGENTS.md, .venv312, .taste-skill and unrelated files. Never run the protected parser test, force-push, merge, delete the branch or deploy.

## Resume point

The last pushed commit is 34e60f3a919b1f2a41ff71abb32ff325595cf2e9. All seven jobs passed on exact-SHA CI run 48236304401. Current uncommitted work adds home ZIP attachment and pending-import polling, responsive 3D fullscreen and smooth camera transitions, numbered source evidence, and safe Copilot streaming. Provider streaming reserves and settles one attempt without retrying partial output. Checked complete paragraphs are published under task fencing and personal SSE snapshots re-authorize active identity/membership on every read. Streaming checks passed 48 provider/metering/privacy/authorization tests and 27 additional workflow/repository regressions. The browser suite passed 33 checks with one intentional mobile skip before the final confirmed-review action. Frontend tests now pass 82 checks. The final desktop/mobile browser run passed (saved Playwright status passed, no failed tests), including confirmed review actions. Actual private SSE transport returned snapshots and a terminal event with private/no-store caching; provider attempt counts remained two before and after. Commit/push this milestone and verify its exact SHA.

Implemented foundations include goal-first home, Guided/Professional navigation, resumable onboarding, contextual private worker-backed Copilot, typed read-only evidence search, source citations, cancellation, readonly syntax editor and Find, source tabs and symbols, eight-stage project journey, graph-derived learning and quizzes, five graph-based WebGL views and paginated 3D snapshot changes, source comparisons, scoped agent launches and recorded dependency maps. Existing approval and security boundaries remain in place.

Real repository acceptance used 476 tracked source files (3,472,648 bytes) at 0b3a901. Analysis recorded 3,718 nodes and 7,467 relationships. Five graph-based 3D modes, code workspace and learning passed using the actual API and worker, with no browser errors. A real composed review completed inventory, structure and report while skipping the unselected risk check.

The user explicitly authorized one live Gemini Copilot verification with a two-request, 16,000-token cap. Both organization and project enforce those limits. Both approved provider attempts succeeded on gemini-2.5-flash. The first exposed imprecise model line counts; authoritative source-line prefixes were added, and the second returned accurate source ranges with a bounded evidence-window citation. Aggregate reported tokens are recorded in LIVE_COPILOT_VERIFICATION.json. The two-request allowance is exhausted; make no further automatic provider calls. Pricing is unconfigured, so cost is unknown rather than zero. Credentials exist only in server/worker environments and are not committed. Initial automatic approval rejection was resolved by the user's explicit authorization. The first submission failed before a provider call because organization budget configuration was missing; the same approved cap was then applied at both scopes. Do not make further automatic provider calls for this verification.

Local review is http://127.0.0.1:3022, API 8022, isolated review-20261209.db. Review-owned process IDs, identity and scripts are under ignored outputs/v2-local-review. Restart only those known processes after a new build. The launch script defaults to AI disabled; -LiveGemini enables the authorized existing integration under the saved caps. Older worker sessions use a different database and must not be repurposed. No deployment was performed.

Verification: 82 frontend tests, strict lint/types and production build passed. The full desktop/mobile browser suite passed. Targeted streaming/provider/metering/privacy checks passed 48 tests, with 27 additional workflow/repository regressions. All seven CI jobs passed at 34e60f3; the next milestone still requires its own exact-SHA CI verification. Synthetic import measurements and prior broad Python results are retained in the linked verification records.

## Remaining acceptance

Approved code-mutating Copilot tools, broader decision/memory workflows, source-diff refinement and full graph evolution/runtime tracing remain open. The current contextual action creates only a confirmed read-only evidence review. The composer deliberately accepts supported read-only review checks; arbitrary custom workflows are unsupported. Complete product-to-API reconciliation and remaining journey acceptance, then prepare the comprehensive main comparison and draft PR. Do not present all 13 phases as complete yet. Two existing SRS benchmark traceability failures were reproduced with original thresholds; see BENCHMARK_FINDINGS.md.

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
