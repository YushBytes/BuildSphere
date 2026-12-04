# Phase status

_Last updated: 2026-12-05._

| Phase | Name | Status | Evidence |
|---|---|---|---|
| 0 | Repository Audit | ✅ Completed | [`PHASE_0_REPOSITORY_AUDIT.md`](../phases/PHASE_0_REPOSITORY_AUDIT.md) |
| 1 | Platform Foundation, Security Hardening and initial Boom integration | ✅ Completed, with deferred items | [`PHASE_1_PLATFORM_FOUNDATION.md`](../phases/PHASE_1_PLATFORM_FOUNDATION.md) |
| 2 | BuildSphere Intelligence | ✅ Completed | [`PHASE_2_BUILDSPHERE_INTELLIGENCE.md`](../phases/PHASE_2_BUILDSPHERE_INTELLIGENCE.md) |
| 3 | Boom Engine Hardening and Orchestration | ✅ Completed, with deferred items | [`PHASE_3_BOOM_ENGINE_ORCHESTRATION.md`](../phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md) |
| 4 | Agent Runtime | ✅ Completed, with deferred items | [`PHASE_4_AGENT_RUNTIME.md`](../phases/PHASE_4_AGENT_RUNTIME.md) |
| 5 | Project Intelligence | ✅ Completed, with deferred items | [`PHASE_5_PROJECT_INTELLIGENCE.md`](../phases/PHASE_5_PROJECT_INTELLIGENCE.md) |
| 6 | Assembly Sandbox | ✅ Completed, with deferred items | [`PHASE_6_ASSEMBLY_SANDBOX.md`](../phases/PHASE_6_ASSEMBLY_SANDBOX.md) |
| 7 | Quality Guardian | ✅ Completed, with deferred items | [`PHASE_7_QUALITY_GUARDIAN.md`](../phases/PHASE_7_QUALITY_GUARDIAN.md) |
| 8 | Recovery Engine | ✅ Completed, with deferred items | [`PHASE_8_RECOVERY_ENGINE.md`](../phases/PHASE_8_RECOVERY_ENGINE.md) |
| 9 | Delivery Platform | Not started | — |
| 10 | User Experience Platform | Not started | — |
| 11 | End-to-End Integration | Not started | — |
| 12 | Production Hardening and BuildSphere Bench | Not started | — |

## Latest verification (Phase 8)

| Check | Result |
|---|---|
| Test suite, SQLite | 836 passed, 17 skipped locally (14 opt-in real-runtime tests, 2 PostgreSQL-only, 1 symlink test Windows does not permit) |
| Test suite, PostgreSQL 16 (disposable container, incl. PostgreSQL-integration tests) | 841 passed, 15 skipped locally |
| Alembic | upgrade → check (no drift) → downgrade → upgrade, PostgreSQL 16 and SQLite |
| Lint / format / types | ruff baseline + strict: pass; format: pass; mypy: no issues (136 files) |
| Real runtime, `standard` profile (runc) | Recovery real tests: 2 passed with the digest-pinned tool image (deterministic F401 repair ends VERIFIED on real evidence) |
| Real runtime, `hardened` profile (gVisor) | CI `sandbox-real` (gVisor `release-20261130.0`): sandbox 9, quality 3, recovery 2 passed; not run locally |
| Compose integration (Agent Runtime; Project Intelligence; Assembly Sandbox; Quality Guardian; Recovery Engine) | all five pass locally; CI `docker` job |
| Migrations | linear chain of 13 revisions, head `c0d1e2f3a4b5` (Recovery Engine) |
| GitHub Actions | Run 47410430575 on `d8f7fbd`: all four jobs green; PostgreSQL 842 passed / 14 skipped, SQLite 837 passed / 16 skipped (details in [`PHASE_8`](../phases/PHASE_8_RECOVERY_ENGINE.md#test-evidence)) |

## Open items carried forward

| Item | Blocks |
|---|---|
| Real end-user authentication (managed provider; vendor not chosen; boundary in place, ADR-012) | Any exposure to real users |
| Credentials vault + `platform_credentials` constraint fix | Private repository import (Project Intelligence), Delivery Platform |
| Member invitation / role management endpoints | Multi-user organizations |
| Per-client rate limiting (spend is budget-bounded; body size limited) | Public exposure |
| Usage reservation reconciliation sweep (ADR-008) | Long-running operations hygiene |
| Run cancel/resume restricted by role (any member today) | Multi-user organizations |
| Sandbox network allowlists (egress proxy), preview servers, dependency caches (ADR-015) | Dependency installation from registries, live previews |
| Dedicated sandbox worker host with gVisor (deployment) | Production use of the Assembly Sandbox |
| External security assessment of the sandbox | Exposure to untrusted users |
| Persistent agent/project memory (deferred, ADR-013) | Cross-execution knowledge |
| Agent approval expiry sweeper (expiry enforced at decision/resume) | Hygiene |
| Private GitHub repositories (deferred, ADR-014) | Needs credentials vault + verified auth |
| Deep analysis beyond Python (JS/TS/SQL heuristic; others inventory-only) | Richer X-Ray for non-Python repositories |
| Vulnerability coverage depends on an operator-installed offline advisory bundle; no network-backed feed (ADR-016) | Current vulnerability data |
| Quality Guardian execution checks beyond Python (toolchain images, dependency caches) | Verifying non-Python projects |
| Non-SQLite disposable databases, runtime API tests, browser accessibility scans, benchmarks (ADR-016) | Deeper verification |
| Promotion of verified repairs into workspaces/branches/commits (ADR-017) | Delivering repairs (Phase 9) |
| Repairs for dependency, secret and environment categories; formatter-generated fixes (ADR-017) | Broader automated repair |
| Intelligence UI (no frontend exists) | Phase 10 |
| Intelligence output-quality evaluation (datasets, scoring) | Confidence in model output beyond schema validity |
