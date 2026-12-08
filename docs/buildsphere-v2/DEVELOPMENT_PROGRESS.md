# BuildSphere 2.0 development progress

## Phase 1 · Product audit and UX architecture · IN PROGRESS

The development branch tracks `origin/feature/buildsphere-v2`. Its starting point is `c66413a575650e04e872781b8c5165a35ada732a`, verified by fetching the YushBytes/BuildSphere origin. The baseline push succeeded.

The first change extends the CI push trigger to this branch. All seven original job definitions stay in the workflow. Compare the workflow diff and verify remote jobs against each pushed SHA.

The home route polls five systems per project across up to six projects every 20 seconds. Delivery lookup errors become empty lists, and unknown running counts can contribute zero to the displayed total. A task-first home can eliminate that fan-out and keep system-specific failures visible at their point of use.

Project X-Ray already reads analysis-scoped nodes, edges, statistics, detail and bounded traversal. Its existing graph and tables provide accessible alternatives to the planned 3D scene. The analyses request currently falls through to the import empty state on error.

## Resume point

Reconcile the [existing feature-to-API inventory](../frontend-rebuild/FEATURE_API_MATRIX.md) with the current router and typed client. Complete the Phase 1 audit, map the six user journeys, then implement the frontend against these contracts. Keep the same-origin proxy, project authorization and digest-bound approvals at every entry point.

## Subsequent phases

| Phase | Outcome | Status |
| --- | --- | --- |
| 2 | Frontend shell and design system | NOT STARTED |
| 3 | AI-first home and onboarding | NOT STARTED |
| 4 | Context-aware Copilot | NOT STARTED |
| 5 | Guided lifecycle | NOT STARTED |
| 6 | Six 3D X-Ray modes | NOT STARTED |
| 7 | Interactive code workspace | NOT STARTED |
| 8 | Project learning | NOT STARTED |
| 9 | Agent execution views | NOT STARTED |
| 10 | Quality, recovery and health | NOT STARTED |
| 11 | End-to-end backend integration | NOT STARTED |
| 12 | Performance, security and journey tests | NOT STARTED |
| 13 | Local review, final CI and pull request | NOT STARTED |

## Local files

Preserve the untracked parser test, web agent instructions and taste-skill files and the local Python environments. Exclude the protected parser path explicitly when running local pytest discovery.
