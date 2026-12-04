# Phase status

_Last updated: 2026-12-03._

| Phase | Name | Status | Evidence |
|---|---|---|---|
| 0 | Repository Audit | ✅ Completed | [`PHASE_0_REPOSITORY_AUDIT.md`](../phases/PHASE_0_REPOSITORY_AUDIT.md) |
| 1 | Platform Foundation, Security Hardening and initial Boom integration | ✅ Completed, with deferred items | [`PHASE_1_PLATFORM_FOUNDATION.md`](../phases/PHASE_1_PLATFORM_FOUNDATION.md) |
| 2 | BuildSphere Intelligence | ✅ Completed | [`PHASE_2_BUILDSPHERE_INTELLIGENCE.md`](../phases/PHASE_2_BUILDSPHERE_INTELLIGENCE.md) |
| 3 | Boom Engine Hardening and Orchestration | ✅ Completed, with deferred items | [`PHASE_3_BOOM_ENGINE_ORCHESTRATION.md`](../phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md) |
| 4 | Agent Runtime | ✅ Completed, with deferred items | [`PHASE_4_AGENT_RUNTIME.md`](../phases/PHASE_4_AGENT_RUNTIME.md) |
| 5 | Project Intelligence | ✅ Completed, with deferred items | [`PHASE_5_PROJECT_INTELLIGENCE.md`](../phases/PHASE_5_PROJECT_INTELLIGENCE.md) |
| 6 | Assembly Sandbox | ✅ Completed, with deferred items | [`PHASE_6_ASSEMBLY_SANDBOX.md`](../phases/PHASE_6_ASSEMBLY_SANDBOX.md) |
| 7 | Quality Guardian | Not started | — |
| 8 | Recovery Engine | Not started | — |
| 9 | Delivery Platform | Not started | — |
| 10 | User Experience Platform | Not started | — |
| 11 | End-to-End Integration | Not started | — |
| 12 | Production Hardening and BuildSphere Bench | Not started | — |

## Latest verification (Phase 6)

| Check | Result |
|---|---|
| Test suite, SQLite | 695 passed, 11 skipped (9 opt-in real-runtime probes, 2 PostgreSQL-only) |
| Test suite, PostgreSQL 16 | 695 passed locally (PostgreSQL-integration tests skipped); 700 passed, 9 skipped in CI |
| Alembic | upgrade → check (no drift) → downgrade → upgrade, PostgreSQL 16 and SQLite |
| Lint / format / types | ruff baseline + strict: pass; format: pass; mypy: no issues (95 files) |
| Real-runtime sandbox probes, `standard` profile (runc) | 9 passed locally (Docker Desktop 29.8.0) |
| Real-runtime sandbox probes, `hardened` profile (gVisor) | 9 passed in the CI `sandbox-real` job (gVisor `release-20261130.0`); not run locally |
| Compose integration, fake LLM + fake sandbox runtime (Agent Runtime; Project Intelligence; Assembly Sandbox) | pass locally; CI `docker` job |
| Migrations | linear chain of 11 revisions, head `a8b9c0d1e2f3` (Assembly Sandbox) |
| GitHub Actions | Run 47307151093 on `c9d1b8a`: all four jobs green (details in [`PHASE_6`](../phases/PHASE_6_ASSEMBLY_SANDBOX.md#test-evidence)) |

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
| Vulnerability verdicts and coverage for imported repositories | Quality Guardian (Phase 7) |
| Intelligence UI (no frontend exists) | Phase 10 |
| Intelligence output-quality evaluation (datasets, scoring) | Confidence in model output beyond schema validity |
