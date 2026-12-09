# Verification scope

The feature branch has seven preserved CI jobs. Exact SHA results are recorded in CI_VERIFICATION_LOG.md. A green earlier SHA does not verify an uncommitted milestone.

Current review milestone: 94 frontend tests passed; strict lint/types and production build passed. The browser suite passed 48 checks with two intentional mobile skips including server-scoped X-Ray additions. The latest backend selection passed 79 regressions; the full local suite then passed 1,042 tests with 25 environment/opt-in skips. All seven exact-SHA CI jobs passed at c8bb527, and final visual changes require their own head check. SQLite migration upgrade/drift-check/downgrade/re-upgrade passed. Final counts are maintained in DEVELOPMENT_PROGRESS.md after subsequent runs.

| Requested journey | Evidence and limits |
| --- | --- |
| New user | Browser first-run development identity, goal selection, project creation and guide resume. Production OIDC needs configured services. |
| Build project | Browser brief submission/artifact review; existing lifecycle integration exercises planning and approvals. A complete newly generated application was not live-built with a provider in this verification. |
| Understand repository | Actual tracked BuildSphere source import, completed analysis, five WebGL modes, source and learning. Two genuine source-grounded Copilot checks succeeded. |
| Learn project | Browser roadmap, progress reload, evidence-based questions, interview prompt and presentation/export. Persistent learning progress is browser-local. |
| Improve project | Browser quality/recovery evidence; preserved integration and real-runtime CI exercise approval-bound repair and verification. No production repository was repaired. |
| Monitor agents | Browser scoped agent launch, ordered activity and dependency map; backend workflow tests cover failure/cancel/retry and approval isolation. |
| Compare versions | Database/API inventory and relationship differences, source window diffs, desktop/mobile comparison and withheld-source behavior. Real two-revision acceptance passed with 19 added/30 modified files and 160 added/74 removed extracted relationships. |
| Prepare delivery | Browser case/readiness review; existing cross-system/runtime CI checks delivery builds. No deployment was requested or performed. |
| Security | Project/analysis/source/turn/decision isolation, active membership streaming rechecks, credential withholding, idempotency and no-approval-bypass tests. |
| Large repository | Saved synthetic 40/500/2500-file import measurements and real 476-file acceptance. Server scoping and bounded scene detail need final acceptance; no GPU/production load certification. |

Original benchmark thresholds remain unchanged; two SRS traceability failures are documented in BENCHMARK_FINDINGS.md. Test fixtures, real API checks, live provider checks and synthetic performance measurements are distinguished explicitly.
