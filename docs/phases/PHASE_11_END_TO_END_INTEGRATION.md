# Phase 11: End-to-End Integration, System-Wide Validation and Workflow Reliability

**Goal:** prove that the systems built in Phases 1–10 work as one platform. The output of each system must be the
valid, bound and re-verified input of the next; failures must stop the lifecycle honestly; tenants must be isolated
everywhere; and the frontend must agree with the backend in a real browser.

Audit: [`PHASE_11_INTEGRATION_AUDIT.md`](PHASE_11_INTEGRATION_AUDIT.md). Architecture:
[`END_TO_END_INTEGRATION.md`](../architecture/END_TO_END_INTEGRATION.md). Test strategy:
[`INTEGRATION_TEST_STRATEGY.md`](../testing/INTEGRATION_TEST_STRATEGY.md).

## Starting point (verified)

`main` and `origin/main` were at `166556c` (Phase 10, CI green). The repository had no cross-system integration
suite: each system was tested on its own, plus six compose smokes and frontend tests that used captured responses.

## Delivered

| Workstream | Deliverable |
|---|---|
| A. Integration audit | Ten findings, each with evidence and a resolution ([audit](PHASE_11_INTEGRATION_AUDIT.md)) |
| B. Canonical lifecycle | `tests/integration/test_lifecycle.py`: one 30-step test from idea to deployment through the public API, with every hand-off, hash binding and wrong-hash refusal asserted |
| C. Boom orchestration | Workflow ownership (`Registry.set_workflow_owner`, `RunRead.managed_by`, `409 managed_by_domain`); tests for owned versus generic cancellation, reconciliation of lost wake-ups and duplicate wake-ups. Still one engine. |
| D. Integrity | Tampered release artifact, change set and verified-input manifest; missing evidence; insufficient profile; replayed approvals: all fail closed with recorded reasons. Fixed a deployment integrity failure that crashed instead of being recorded. |
| E. Approvals | Read-only project-level agent approvals list (`GET /v1/projects/{id}/agent-approvals`); decisions stay with each system. Member refusal tested on every admin decision. No generic approval endpoint. |
| F. Failure scenarios | All 20 mapped to tests ([strategy](../testing/INTEGRATION_TEST_STRATEGY.md#failure-scenario-coverage-phase-11-workstream-f)); new cross-system tests where coverage was missing |
| G. Multi-tenant security | `tests/integration/test_tenant_isolation.py`: OpenAPI-driven matrix over all 168 project-scoped operations, resource-id substitution on 94, organization routes, member decisions, forged identities, 500s without internals |
| H. Frontend integration | Agent status fix; Approval Center uses the new list; engineering-plan panel; owned runs labelled with links to their owner; global invalid-identity handling; corrected permission text; inert proxy responses; identity-switch race fixed; bundle secret scan; **live browser e2e against a real backend** (`web/e2e-live`) |
| I. Observability | Correlation map (run → domain record → sandbox job → authorizing decision → report chain → audit) documented and asserted by the lifecycle |
| J. Test infrastructure | One composed fixture (`tests/integration/conftest.py`) with every workflow, scripted LLM, fake sandbox with input-derived harness results, labelled fake providers; bounded progress; disposable databases |
| K. CI | New `integration` job (PostgreSQL 16 and SQLite, SQLite Alembic round trip); `test` job excludes `tests/integration`; strict lint covers `tests/integration`; bundle scan in `frontend`; live browser e2e in `docker` against the compose stack |

### Backend changes

- `src/boom/engine/registry.py`: workflow owner map.
- `src/boom/engine/api.py`: `managed_by` on runs; generic cancel/resume refuse owned runs (`409 managed_by_domain`).
- `src/workflows/{sandbox,quality,recovery,delivery}.py`: register ownership.
- `src/workflows/agents_api.py`: `GET /v1/projects/{project_id}/agent-approvals?status=&limit=` (read-only).
- `src/workflows/delivery.py`: `DeployHandler` records the attempt before its checks, so every refusal is a legal,
  recorded `DEPLOYING → FAILED`.
- No migration was needed (Alembic head unchanged: `d1e2f3a4b5c6`).

### Frontend changes

`hooks.ts` (Approval Center), the agent execution page, the run detail page (ownership), `engineering-plan.tsx`, the
Intelligence page, `providers.tsx` (401 signal, identity switch), `app-shell.tsx`, onboarding (reason notice), the
proxy (CSP, nosniff), `scripts/scan-bundle.mjs`, `playwright.live.config.ts`, `e2e-live/live.spec.ts`, and fixtures
recaptured from the real backend.

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Integration audit from source | ✅ | `PHASE_11_INTEGRATION_AUDIT.md` |
| Canonical lifecycle passes end to end | ✅ | `test_canonical_lifecycle` |
| Hashes bound and re-verified at every gate | ✅ | Wrong-hash refusals at brief, quality plan, recovery proposal, change set, release and deployment |
| Boom orchestrates every system; no second engine | ✅ | One composed registry; ownership enforced on generic controls |
| Integrity fails closed | ✅ | `test_cross_system.py` integrity tests |
| Approvals stay with their owning systems | ✅ | Member refusals; read-only agent approval list |
| 20 failure scenarios covered | ✅ | Strategy doc mapping |
| Multi-tenant isolation over the whole API | ✅ | `test_tenant_isolation.py` |
| No secrets in the browser | ✅ | Bundle scan (canary key at build time); live e2e checks HTML and scripts |
| Frontend works against the real backend | ✅ | `web/e2e-live` (4 tests) |
| Fake providers never presented as live | ✅ | Lifecycle report labels; live e2e capability text |
| CI green on the final commit | ✅ | [Verification](#verification) |

## Verification

| Check | Result |
|---|---|
| Integration suite, local (SQLite) | 14 passed |
| Affected suites, local | delivery 71 passed / 2 skipped; boom, project_intel workflow API, agents API, intelligence API 108 passed |
| Full suite, local (SQLite, excluding `tests/integration`) | 908 passed / 23 skipped (all opt-in: real runtime, fixture capture, PostgreSQL URL) in 10 min 45 s, on the final backend code |
| Frontend, local | Vitest 65 passed; ESLint 0; TypeScript strict 0; production build OK; bundle scan passed (45 assets; planted leak detected); Playwright (captured) 13 passed / 1 skipped; **Playwright live 4 passed** against a real API on a fresh Alembic-migrated database |
| Lint and types | ruff baseline, strict (incl. `tests/integration`) and format pass; mypy 152 files clean |
| GitHub Actions | Run [47570848132](https://github.com/YushBytes/BuildSphere/actions/runs/47570848132) on `23a39bf`: all six jobs green. Integration 14 passed on PostgreSQL 16 and 14 on SQLite (plus a SQLite Alembic round trip); full suite PostgreSQL 914 passed / 20 skipped, SQLite 909 passed / 22 skipped; gVisor sandbox 9, quality 3, recovery 2, delivery 2; six compose smokes PASS; **live browser e2e against the compose stack 4 passed**; frontend Vitest 65, bundle scan passed (45 assets), Playwright 13 passed; npm audit 0; pip-audit clean |

## Not done in this phase (unchanged limits)

- Production authentication: the development identity remains development-only (ADR-012).
- Secrets vault and live repository/deployment providers (ADR-018). The lifecycle uses labelled fakes.
- Role restriction of generic run controls for unowned runs.

Phase 12 (Production Hardening and BuildSphere Bench) has not started.
