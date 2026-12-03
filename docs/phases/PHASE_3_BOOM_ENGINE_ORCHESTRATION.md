# Phase 3: Boom Engine Hardening, Durable Task Orchestration, Intelligence Integration and Execution Infrastructure (completed)

**Goal:** turn Boom into a durable, generic orchestration engine; run Intelligence generation through it with metered LLM access and human approval; make specification snapshots trustworthy inputs for planning; and lay the execution infrastructure (artifacts, workspaces, sandbox contract) without executing untrusted code.

**Product-owner decisions:**

- **MVP:** Track 1, "Engineering Brief You Can Trust".
- **Budgets:** configurable, with no amounts chosen.
- **Legacy pipeline:** retired.
- **Authentication:** managed, behind a provider-neutral boundary; no vendor chosen.
- **Sandbox:** self-hosted target; nothing is executed in Phase 3.
- **License:** deferred, so no LICENSE file.

Decisions: [ADR-007](../decisions/ADR-007-boom-task-orchestration.md) to [ADR-012](../decisions/ADR-012-identity-boundary.md). Design: [`boom-engine.md`](../architecture/boom-engine.md). APIs: [`workflows-api.md`](../api/workflows-api.md), [`intelligence-api.md`](../api/intelligence-api.md). Security: [`SECURITY_OVERVIEW.md`](../security/SECURITY_OVERVIEW.md).

## Commits (on `main`)

| Commit | Scope |
|---|---|
| `c8408f0` | Intelligence trust: freshness, provenance, canonical hashing, snapshots, version-bound approval, independent intake |
| `cea0e28` | Retire legacy pipeline (410s), tenant UUID workspaces, request body limits |
| `65fe55e` | Boom task engine |
| `c78359b` | Usage ledger and budgets |
| `78de173` | Artifact registry |
| `42f481c` | Async Engineering Brief, approval gate, planning workflow, worker CLI |
| `f4351d0` | Identity boundary, sandbox contract |
| `df6d6b6` | Security fix: tenant-scoped budget lookup |
| `2d251d6` | Test isolation fix |
| (this doc) | Documentation |

## Delivered

| # | System | Implementation |
|---|---|---|
| 1 | Intelligence correctness and provenance | Idea revisions and clarification revision tracked in `based_on`; freshness evaluation (`IDEA_REVISED`, `CLARIFICATIONS_RESOLVED`, `REQUIREMENTS_CHANGED`, `TECHNOLOGY_CHANGED`); deterministic readiness (`contracts/readiness.py`); explicit claims need verified verbatim quotes (otherwise relabeled `inferred`); blocking dismissals need an assumption |
| 2 | Immutable snapshots and approval | `bs-json-c14n/1` canonical SHA-256; immutable snapshots with `based_on`; owner/admin decision bound to snapshot id and hash; `accept_snapshot` re-verifies everything; planning runs bound to (id, version, hash) and re-validated at execution |
| 3 | Generic task orchestration | DAG with `succeeded` / `completed` conditions and skip propagation; cycle-checked definitions; versioned handler registry; explicit task and run state machines; task-level claims, leases, heartbeats and fencing; bounded retries with exponential backoff, jitter and deadlines; durable cooperative cancellation; resume; gate tasks; type-independent run status; idempotent creation (409 on a different payload); PostgreSQL concurrency |
| 4 | Ordered events and observability | Gapless per-run sequence under the run lock; scrubbed, size-capped payloads; SSE with `Last-Event-ID` / `?after=`; run, task and attempt APIs with error codes |
| 5 | Global LLM usage ledger | `MeteredLLMClient` reserves and settles every attempt (failures included); single-attempt provider factory; budgets by organization, project, member, run and task over hour, day, month or total; request, token and cost limits; atomic row-locked reservation; `enforce` default, `unrestricted` refused in production; fail closed; no-bypass AST test |
| 6 | Artifact and evidence registry | Metadata table plus content-addressed blobs under the tenant workspace; SHA-256 and size verified on read; idempotent per (task, name); tenant-scoped API |
| 7 | Async Intelligence through Boom | `engineering_brief@1` (freshness-aware, metered, idempotent across crashed attempts); approval gate that never auto-approves; brief-run and approval APIs; synchronous generation retired (410) |
| 8 | Legacy retirement | Legacy modules deleted; routes return 410 with replacements; legacy run history read-only |
| 9 | Workspaces and sandbox contract | `orgs/<org>/projects/<project>/runs/<run>` from validated UUIDs; atomic, link-refusing writes; `SandboxJobSpec` v1 (contract only, test-enforced non-execution) |
| 10 | Platform | Provider-neutral identity boundary (`dev_header` explicitly unverified); global request body limit |

**Migrations** (additive, after `7c3d9e4a1f20`):

- `9b2e5d7c3a10`: trust and approvals;
- `b3c4d5e6f7a8`: Boom engine;
- `c4d5e6f7a8b9`: usage ledger;
- `d5e6f7a8b9c0`: artifacts.

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Idea revisions and clarification freshness tracked; dependents invalidated | PASS | `tests/intelligence/test_trust_workflow.py`, `test_readiness_and_intake.py` |
| Honest provenance (verified quotes, relabeling, user edits) | PASS | provenance tests in `tests/intelligence` |
| Deterministic readiness | PASS | `check_specification` tests |
| Canonical hashing; immutable snapshots; version-bound approval | PASS | canonical/snapshot/decision tests |
| Boom independently validates stored snapshots; runs keep the exact snapshot | PASS | intake tests; `test_planning_rejects_a_snapshot_that_became_stale_before_execution`; plan records the snapshot hash |
| Task model, DAG dependencies, conditional skips, cycle prevention | PASS | `tests/boom/test_engine.py` |
| Versioned handler registry | PASS | registry tests |
| Explicit state machine | PASS | `test_illegal_task_transitions_raise`, lifecycle tests |
| Claims, leases, heartbeats, fencing | PASS | `test_expired_lease_is_recovered_and_the_stale_worker_is_fenced`, `test_heartbeat_keeps_a_long_task_from_being_reclaimed` |
| Bounded retries, backoff, jitter, deadlines | PASS | retry and deadline tests |
| Durable cooperative cancellation | PASS | cancellation tests (engine and brief workflow) |
| Run status independent of task type | PASS | `derive_run_status`; gate tests |
| Concurrency on PostgreSQL | PASS | concurrent claims and events, 12-thread reservation test; all run on PostgreSQL 16 locally and in CI |
| Idempotency; conflict on a different payload | PASS | engine and API idempotency tests |
| Durable ordered events; resumable SSE | PASS | `test_events_stream_is_ordered_and_resumable`, gapless-sequence tests |
| Every provider attempt reserved and settled, including failures | PASS | `tests/usage/test_metering.py` |
| Configurable budgets, no hardcoded amount, production fails closed | PASS | `tests/usage/test_ledger.py` (policy tests) |
| Atomic, concurrency-safe, no bypass | PASS | concurrent reservation test; `test_no_bypass.py`; tenant-scoped lookup test |
| Artifact hashes, integrity, tenant isolation, no DB blobs | PASS | `tests/artifacts` |
| Async Engineering Brief via Boom; approval required; no auto-approve | PASS | `tests/intelligence/test_api.py::test_full_workflow_over_http`, `tests/workflows` |
| Legacy pipeline retired | PASS | `tests/test_api_service.py` (410s, modules absent) |
| Workspaces by trusted ids; filesystem protections | PASS | `tests/test_path_containment.py` |
| Sandbox job spec contract, documented, no execution | PASS | `tests/boom/test_sandbox_contract.py`, ADR-011 |
| Migrations: additive, upgrade, downgrade, re-upgrade, drift check | PASS | PostgreSQL 16 and SQLite locally; PostgreSQL in CI |
| APIs with authorization and request size limits | PASS | cross-tenant and role tests; 413 tests |
| Documentation (status, architecture, ADRs, acceptance, API, security) | PASS | this document and the linked documents |
| Security review | PASS | `SECURITY_OVERVIEW.md` § Phase 3 review; one finding fixed |
| GitHub CI green on `main` | Verified at delivery | see `PHASE_STATUS.md` |
| Real end-user authentication | DEFERRED | Vendor not chosen (ADR-012) |
| Sandbox runner / code execution | DEFERRED | Contract only, by decision |
| Usage reservation reconciliation sweep | DEFERRED | Fails safe today (ADR-008) |
| Docker compose live run of the async flow with a real provider | NOT VERIFIED | Deliberately not run: no live Gemini calls (Phase 2 incident). The image build and compose validation run in CI |

## Test evidence (local, before push)

| Check | Result |
|---|---|
| Suite, SQLite | **422 passed, 2 skipped** (PostgreSQL-only integration tests) |
| Suite, PostgreSQL 16 | **427 passed** |
| Every test module in isolation | pass (`tests/test_parser.py` is protected and was never run) |
| New Phase 3 test areas | `tests/boom` 54, `tests/usage` 30, `tests/artifacts` 7, `tests/workflows` 7, `tests/test_identity.py` 5; `tests/intelligence` 153 (HTTP tests rewritten for the async flow) |
| Alembic | upgrade → check (no drift) → downgrade base → upgrade, on PostgreSQL 16 and SQLite |
| ruff | baseline: pass; strict and format over all Phase 3 paths (CI `NEW_CODE`): pass |
| mypy | no issues in 56 source files |
| Live LLM calls | none (all tests use deterministic fakes; CI has no key) |

## Known limitations

See [`SECURITY_OVERVIEW.md`](../security/SECURITY_OVERVIEW.md#known-limitations):

- no real end-user authentication;
- no per-client rate limits;
- any project member can cancel or resume runs;
- orphaned reservations are counted pessimistically;
- planning is structural (workstreams from architecture components), not effort estimation;
- no UI.
