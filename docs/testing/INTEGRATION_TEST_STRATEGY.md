# Integration test strategy

BuildSphere is verified in layers. Each layer answers a different question, and none is presented as evidence for
another.

| Layer | Question | Where | Runs in CI |
|---|---|---|---|
| Unit and system tests | Does each system behave correctly on its own? | `tests/<system>/` | `test` job (PostgreSQL 16 and SQLite) |
| **Cross-system integration** | Do the systems compose? Does one system's output stay valid and bound as the next system's input? | `tests/integration/` | `integration` job (PostgreSQL 16 and SQLite) |
| Real runtime | Does sandboxed execution really isolate, build, verify and repair? | `tests/*/test_docker_real.py` | `sandbox-real` (gVisor, hardened profile) |
| Compose smokes | Does the real image work with real PostgreSQL, migrations, API and worker? | `scripts/compose_*_smoke.py` | `docker` |
| Frontend unit and page tests | Does the UI render real backend contracts correctly? | `web/src/**/*.test.ts(x)`; fixtures captured from the real backend | `frontend` |
| Frontend e2e (captured) | Do the production build's pages work in a real browser (desktop and mobile)? | `web/e2e/` | `frontend` |
| **Frontend e2e (live)** | Do the browser, proxy, API and database agree, with nothing intercepted? | `web/e2e-live/` against the compose stack | `docker` |
| Bundle secret scan | Did server-only code or secrets reach browser assets? | `web/scripts/scan-bundle.mjs` | `frontend` |

## Determinism rules

- **No live external calls.** The LLM is `ScriptedAgentLLM` (agents) or the fake provider (Intelligence). The sandbox
  runtime is `FakeBackend` with harness emulators that derive their results from the actual input files (for
  example, ruff findings are computed from the files being checked). Repository and deployment providers are the
  file-backed fakes (`DELIVERY_FAKE_PROVIDERS=true`). No Gemini or other provider key is used; CI sets a fake key.
- **Fakes are identified.** Every fake reports itself in capabilities, reports and UI badges. Tests assert those labels
  (`"NOT a live repository"`, `"NOT a live deployment"`, `live_deployment_providers == []`).
- **Bounded progress.** Workflows are driven synchronously with `drive_all` (bounded worker loops), not by sleeping.
  The one threaded test (Quality cancellation) polls with a bounded loop.
- **Disposable databases.** SQLite uses per-test databases. PostgreSQL uses a disposable CI service database
  (`BUILDSPHERE_TEST_DATABASE_URL`). Local live runs use a fresh SQLite file migrated by Alembic.
- **Fixtures come from the real backend.** Frontend fixtures are captured by `tests/frontend_contract`
  (`BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1`) and scanned for credential patterns before commit.
- **`tests/test_parser.py` is never collected.** It is excluded by `pyproject.toml` (`addopts`) and every command uses
  `--ignore=tests/test_parser.py` locally.

## The composed fixture

`tests/integration/conftest.py::system` builds one Boom registry containing every workflow (Intelligence, planning,
Project Intelligence, agents, sandbox, quality, recovery, delivery) with the scripted LLM, the fake sandbox backend and
the harness emulators. It installs that registry in the running API (`app.state.boom_registry`), so HTTP requests and
workers share it. The fixture restores the previous state afterwards.

## Suites

### `test_lifecycle.py`: the canonical lifecycle (one test, 30 steps)

idea → Engineering Brief run (blocking clarifications, nothing offered for approval) → answers → second run → wrong
hash refused (409) → exact-hash approval → engineering plan bound to the snapshot hash → archive import → snapshot,
analysis and X-Ray graph → Quality plan approval (wrong hash refused) → gate FAIL with a ruff finding derived from the
file → Recovery case from that finding → diagnosis citing the finding id → exact-hash repair approval (wrong hash
refused) → sandboxed application → independent verification run that PASSes on the expected revision → Delivery change
set from the verified revision (exactly the repaired file) → exact-hash approval → commit verified in the fake
repository (parent, content, default branch untouched) → release built in the sandbox, provenance linking quality and
recovery → release approval (wrong hash refused) → production environment → plan approval (wrong hash refused) → fake
deployment → health PASS → Release Analyst agent review (metered, `approves: false`) → report chain linking every
identifier → every sandbox job traceable to the approval that authorized it, all without network → run ownership
labels → audit records of every human decision.

### `test_tenant_isolation.py`: multi-tenant security

Organization B gets real resources in every system. Organization A then:

- calls **all 168 project-scoped operations** in the live OpenAPI schema with B's project id;
- calls the **94 operations that take a resource id** on A's own project with B's resource ids substituted;
- calls B's organization, member, budget and audit routes.

Nothing may return 2xx. An organization-B *member* is refused every admin decision on B's real pending items, and B's
state is checked afterwards. Missing, wrong and unknown API keys or identities and an injection-shaped user id are all
refused with 401. An unhandled exception returns 500 with no stack trace or internal detail, and a token-shaped value
in a request is never echoed back.

### `test_cross_system.py`: orchestration, integrity and failure paths

Generic run controls refused for owned runs; the owner's cancellation is consistent across case, release and runs. A
lost wake-up is recovered by reconcile, and duplicate wake-ups or replayed decisions change nothing. A tampered release
artifact is never deployed. A tampered change set or verified-input manifest fails closed. Missing evidence and an
insufficient quality profile block delivery. An LLM timeout and an unavailable provider never produce success. A
rejected repair is never applied or delivered.

## Failure scenario coverage (Phase 11, workstream F)

| # | Scenario | Test |
|---|---|---|
| 1 | LLM timeout | `tests/agents/test_runtime.py::test_the_agent_timeout_is_enforced`, `::test_retryable_provider_failures_are_retried_by_boom_and_every_attempt_is_metered`; cross-system: `test_unavailable_providers_and_llm_failures_never_succeed` |
| 2 | Budget exceeded | `tests/agents/test_runtime.py::test_budget_exhaustion_blocks_calls_and_metering_errors_fail_closed`; `tests/intelligence/test_api.py::test_budget_denial_fails_the_task_without_calling_the_provider` |
| 3 | Agent failure (invalid output) | `tests/agents/test_runtime.py::test_invalid_final_output_is_rejected_and_fed_back`, `::test_non_retryable_provider_failures_fail_once_without_leaking` |
| 4 | Agent tool operation rejected | `tests/agents/test_runtime.py::test_a_rejected_operation_never_runs` |
| 5 | Sandbox runtime unavailable or fails to start | `tests/sandbox/test_workflow_api.py::test_runtime_unavailable_fails_closed`, `::test_failure_classification` |
| 6 | Sandbox resource limits | `tests/sandbox/test_workflow_api.py::test_concurrency_limits_hold`; real runtime: `tests/sandbox/test_docker_real.py::test_memory_limit`, `::test_pids_limit` |
| 7 | Sandbox timeout | `tests/quality/test_workflow_api.py::test_sandbox_timeout_is_recorded_as_timed_out` |
| 8 | Artifact collection | `tests/sandbox/test_contract_policy_backend.py::test_only_declared_outputs_are_collected` |
| 9 | Quality incomplete (missing evidence) | `tests/quality/test_workflow_api.py::test_missing_advisory_database_makes_the_run_incomplete_not_clean`; cross-system: `test_missing_evidence_and_an_insufficient_profile_block_delivery` |
| 10 | Quality fail | `test_canonical_lifecycle` (gate FAIL drives recovery) |
| 11 | Recovery proposal rejected | cross-system: `test_rejected_repair_is_never_delivered`; `tests/recovery/test_recovery_flow.py::test_prohibited_repairs_are_rejected_and_never_approvable` |
| 12 | Patch does not apply | `tests/recovery/test_units.py::test_a_patch_never_applies_to_another_revision` |
| 13 | Verification fails | `tests/recovery/test_recovery_flow.py::test_a_repair_that_leaves_the_defect_fails_verification` |
| 14 | Delivery conflict | `tests/delivery/test_units.py::test_changeset_conflicts_and_already_applied` |
| 15 | Release build fails | `tests/delivery/test_deployments.py::test_build_failure_marks_release_failed` |
| 16 | Provider unavailable | cross-system: `test_unavailable_providers_and_llm_failures_never_succeed` |
| 17 | Health check fails | `tests/delivery/test_deployments.py::test_failed_health_check_then_automatic_rollback`, `::test_failed_health_without_previous_deployment_stays_failed` |
| 18 | Worker interruption | `tests/boom/test_engine.py::test_expired_lease_is_recovered_and_the_stale_worker_is_fenced`, `::test_a_task_interrupted_on_every_attempt_fails_without_running_again`; `tests/sandbox/test_workflow_api.py::test_reconcile_removes_orphans_and_fails_lost_jobs` |
| 19 | Duplicate events and decisions | cross-system: `test_a_missed_wakeup_is_recovered_by_reconciliation` (duplicate reconcile, replayed approval) |
| 20 | Cancellation | cross-system: `test_generic_run_controls_cannot_bypass_domain_systems`; `tests/sandbox/test_docker_real.py::test_cancellation_kills_the_container` |

## Integrity (workstream D) coverage

| Adversarial case | Test |
|---|---|
| Modified artifact | `test_a_tampered_release_artifact_is_never_deployed`, `test_a_tampered_change_set_or_verified_input_fails_closed` |
| Stale revision | `tests/recovery/test_units.py::test_a_patch_never_applies_to_another_revision`; `tests/workflows/test_workflows.py::test_planning_rejects_a_snapshot_that_became_stale_before_execution` |
| Wrong project / cross-tenant | `test_foreign_resource_ids_are_refused_inside_your_own_project`, `test_every_project_route_refuses_another_organization` |
| Reused or wrong approval hash | lifecycle (wrong hash refused at five gates); `test_a_missed_wakeup_is_recovered_by_reconciliation` (replay) |
| Changed proposal | `tests/recovery/test_recovery_flow.py::test_stale_or_unexpected_agent_edits_are_rejected` |
| Changed quality profile | `test_missing_evidence_and_an_insufficient_profile_block_delivery` |
| Duplicate | `tests/delivery/test_deployments.py::test_duplicate_release_and_version_policy`; idempotency tests in each system |
| Missing evidence | `test_missing_evidence_and_an_insufficient_profile_block_delivery`; `tests/recovery/test_recovery_flow.py::test_missing_evidence_never_yields_verified` |
| Inconsistent metadata | `test_a_tampered_change_set_or_verified_input_fails_closed` (manifest no longer matches its recorded hash) |

## Running

```bash
# Backend (never collects tests/test_parser.py)
.venv312/Scripts/python.exe -m pytest tests/integration -q --ignore=tests/test_parser.py
BUILDSPHERE_TEST_DATABASE_URL=postgresql+psycopg2://… pytest tests/integration -q   # disposable PostgreSQL

# Frontend
cd web && npm test && npm run build && npm run scan:bundle && npx playwright test

# Live browser e2e against a running API (compose stack or a local disposable one)
LIVE_API_URL=http://127.0.0.1:18000 LIVE_API_KEY=<that stack's test key> npx playwright test -c playwright.live.config.ts
```
