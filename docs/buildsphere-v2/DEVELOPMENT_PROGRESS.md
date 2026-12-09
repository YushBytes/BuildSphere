# BuildSphere 2.0 development progress

## Branch and protections

Develop only on feature/buildsphere-v2, tracking the verified YushBytes/BuildSphere origin. The main baseline is c66413a575650e04e872781b8c5165a35ada732a. Preserve tests/test_parser.py, web/AGENTS.md, .venv312, .taste-skill and unrelated files. Never run the protected parser test, force-push, merge, delete the branch or deploy.

## Resume point

The current uncommitted milestone adds project presentation and speaker-note export, bounded review workflow composition with real worker execution and verified reports, personal conversation-memory controls and safe failure guidance. Finish its final browser checks, commit/push, and verify all seven CI jobs against the exact SHA. The last pushed commit is 386de654bb2f51d17f947fdd9ec5ea2dd2ee32ce.

Implemented foundations include goal-first home, Guided/Professional navigation, resumable onboarding, contextual private worker-backed Copilot, typed read-only evidence search, source citations, cancellation, readonly syntax editor and Find, source tabs and symbols, eight-stage project journey, graph-derived learning and quizzes, five graph-based WebGL views and paginated 3D snapshot changes, source comparisons, scoped agent launches and recorded dependency maps. Existing approval and security boundaries remain in place.

Real repository acceptance used 476 tracked source files (3,472,648 bytes) at 0b3a901. Analysis recorded 3,718 nodes and 7,467 relationships. Five graph-based 3D modes, code workspace and learning passed using the actual API and worker, with no browser errors. A real composed review completed inventory, structure and report while skipping the unselected risk check.

The user explicitly authorized one live Gemini Copilot verification with a two-request, 16,000-token cap. Both organization and project enforce those limits. One provider attempt succeeded on gemini-2.5-flash, reporting 1,168 input and 350 output tokens. It returned a bounded answer and a hash-verified source citation. Pricing is unconfigured, so cost is unknown rather than zero. Credentials exist only in server/worker environments and are not committed. Initial automatic approval rejection was resolved by the user's explicit authorization. The first submission failed before a provider call because organization budget configuration was missing; the same approved cap was then applied at both scopes. Do not make further automatic provider calls for this verification.

Local review is http://127.0.0.1:3022, API 8022, isolated review-20261209.db. Review-owned process IDs, identity and scripts are under ignored outputs/v2-local-review. Restart only those known processes after a new build. The launch script defaults to AI disabled; -LiveGemini enables the authorized existing integration under the saved caps. Older worker sessions use a different database and must not be repurposed. No deployment was performed.

Verification: 78 frontend tests, strict lint/types and production build passed. The latest full browser suite passed 29 checks with one intentional mobile keyboard skip, including conversation controls and report rendering. Twenty-one targeted backend regressions passed after the final changes. The review and architecture set passed 52 tests. Synthetic 40/500/2,500-file import reports are saved. Broad prior Python and separate integration results are retained in historical notes.

At 386de65, the full Python, frontend, Docker integration, cross-system security and operations CI jobs passed. The real gVisor runtime job passed on the unchanged same-SHA retry after a leftover-process probe initially failed. The only remaining failed job was formatting in a new dependency assertion, now corrected locally. All seven must pass on the next pushed SHA before final verification.

## Remaining acceptance

Streaming and approved Copilot mutation tools, broader decision/memory workflows, full graph evolution/runtime tracing and advanced X-Ray interaction acceptance remain open. The composer deliberately accepts supported read-only review checks; arbitrary custom workflows are unsupported. Complete product-to-API reconciliation and remaining journey acceptance, then prepare the comprehensive main comparison and draft PR. Do not present all 13 phases as complete yet. Two existing SRS benchmark traceability failures were reproduced with original thresholds; see BENCHMARK_FINDINGS.md.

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
