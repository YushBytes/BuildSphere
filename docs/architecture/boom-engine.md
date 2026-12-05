# Boom Engine

Boom is BuildSphere's durable orchestration engine. Since Phase 3 it runs **generic workflows**: directed acyclic graphs of versioned tasks. The fixed Phase 1 pipeline is gone. Decisions: [ADR-007](../decisions/ADR-007-boom-task-orchestration.md) (engine), [ADR-008](../decisions/ADR-008-llm-usage-ledger.md) (metering), [ADR-009](../decisions/ADR-009-snapshots-and-approval.md) (approval), [ADR-010](../decisions/ADR-010-legacy-pipeline-retirement.md) (retirement), [ADR-011](../decisions/ADR-011-sandbox-job-contract.md) (sandbox contract).

## Packages

| Path | Responsibility |
|---|---|
| `src/boom/engine/models.py` | `boom_workflow_runs`, `boom_tasks`, `boom_task_dependencies`, `boom_task_attempts`, `boom_workflow_events` |
| `src/boom/engine/states.py` | Task and run state machines; run status derivation |
| `src/boom/engine/registry.py` | `Registry`, `WorkflowDefinition`, `TaskSpec`, handler protocol, `TaskContext`, `TaskOutcome`, `TaskFailure`, `GateDecision` |
| `src/boom/engine/service.py` | Create, advance, claim, start, heartbeat, complete, gates, cancel, resume, events |
| `src/boom/engine/worker.py` | `TaskWorker`: claim, heartbeat, run handler, complete |
| `src/boom/engine/api.py` | `/v1/projects/{id}/runs`: read, cancel, resume, SSE events. Runs of workflows owned by a domain system (`Registry.set_workflow_owner`: sandbox, quality, recovery, delivery) report `managed_by` and are refused by the generic cancel/resume with `409 managed_by_domain` (Phase 11) |
| `src/boom/specification_intake.py` | `accept_snapshot()`: independent re-validation of an approved specification |
| `src/boom/planning.py` | Deterministic engineering plan from an accepted specification |
| `src/boom/sandbox_contract.py` | `SandboxJobSpec` v1: contract only, never executed |
| `src/workflows/` | Composition: Intelligence handlers, approval gate, planning task, workflow definitions, async APIs, worker CLI |

Decoupling, enforced by AST tests:

- Boom imports only `src.intelligence.contracts`;
- Intelligence never imports Boom;
- only `src/workflows` knows both sides.

## Lifecycle

```
create_run ──> tasks: roots READY, others PENDING            (event RUN_CREATED, TASK_READY)
   │
worker.claim_next ──> CLAIMED (lease, fencing token+1, attempt row)
   │  start ──> RUNNING           heartbeat every lease/3 renews; reports cancel requests
   │  handler.run(ctx)            outside any DB transaction
   │  complete(outcome | failure | cancelled), fenced by owner + token
   ├─ succeeded / skipped ──> advance(): promote dependents
   ├─ retryable failure   ──> RETRY_WAIT (backoff with jitter) unless attempts or deadline are exhausted
   ├─ fatal failure       ──> FAILED; dependents CANCELLED (UPSTREAM_FAILED)
   └─ cancelled           ──> CANCELLED
gate task (mode="gate") ──> evaluate(): wait (WAITING_APPROVAL) | pass | skip; resolve_gate() completes it
```

**Suspension (Phase 4).** A worker handler can raise `TaskSuspended`: the task moves `running → waiting_approval`, its lease is released (no worker is held) and `release_suspended()` later makes it `ready` with a fresh deadline and attempt budget. A `still_waiting` check under the run lock covers a decision that lands before the suspension commits. `holds_lease()` lets handlers that persist their own state verify ownership inside their write transaction. Used by the Agent Runtime for tool approvals (ADR-013).

**Task states.** `pending`, `ready`, `claimed`, `running`, `retry_wait`, `waiting_approval`, `cancel_requested`, plus the terminal `succeeded`, `failed`, `cancelled` and `skipped`. Illegal transitions raise `IllegalTransition`.

**Run status** is derived from task statuses alone, regardless of task types:

- `cancelling` when a cancel was requested and work is still in flight;
- `failed` when any task failed;
- `running` while work is active;
- `waiting_approval` when only gates are pending;
- `completed`, `cancelled` or `pending` otherwise.

**Dependencies.** `succeeded` requires the upstream task to have succeeded; upstream skipped means the dependent is skipped too (`UPSTREAM_SKIPPED`). `completed` is satisfied by either succeeded or skipped.

## Concurrency and correctness

- **One lock order.** Every mutation first runs `UPDATE boom_workflow_runs SET updated_at …` for its run (a row lock on PostgreSQL, the write lock on SQLite), then touches tasks.
- **Ordered events.** Each event takes `seq = event_seq + 1` under the run lock, so per-run sequences are gapless and committed in order. SSE clients resume with `Last-Event-ID` or `?after=`.
- **Claims.** Candidates are found without locks, then re-checked under the run lock, so only one worker wins each task. Tests: 4 workers × 24 tasks, each executed exactly once (CI, PostgreSQL 16).
- **Fencing.** Every claim increments `fencing_token`. `complete()`, `start()` and heartbeats act only if `(lease_owner, fencing_token)` still match. A worker that lost its lease cannot overwrite the new owner's result.
- **Crash recovery.** A claimed or running task whose lease has expired is reclaimed, and the lost attempt is recorded (`lost`). When every attempt has been used, it fails with `LEASE_EXPIRED_EXHAUSTED` instead of running again.
- **Deadlines.**
  - `deadline_at = ready_at + total_timeout_seconds` is checked at claim time and before any retry is scheduled.
  - A retry that would land after the deadline fails with `DEADLINE_EXCEEDED`.
  - `attempt_timeout_seconds` sets `ctx.timed_out`, giving the code `ATTEMPT_TIMEOUT` (retryable).
- **At-least-once delivery.** Handlers must be idempotent. Intelligence handlers pass `task_id`, so a re-executed attempt reuses the artifact an earlier attempt stored and makes no second provider call.
- **Cancellation.** `cancel_run` cancels queued work immediately and moves running tasks to `cancel_requested`. Handlers observe it through `ctx.should_stop()` / `ctx.raise_if_cancelled()`, and the metered LLM client refuses to start provider attempts. Results arriving after the cancel are discarded.
- **Resume.** It re-runs failed, cancelled and upstream-skipped tasks with a fresh attempt budget. Succeeded tasks never run again.
- **Idempotent creation.** `(project_id, idempotency_key)` is unique. A replay with the same request hash returns the existing run; a different request raises `RunConflict` (HTTP 409).
- **Event payloads** are scrubbed of secret-like keys and capped at 4 KB.

## Workflows (Phase 3)

**`engineering_brief@1`**

```
requirements ─> clarifications ─┬─> srs ──────────────────┐
                                ├─> feasibility ──────────┤
                                └─> technology ─> architecture ─┴─> snapshot ─> approval (gate)
```

- Every step depends on `completed`, and a step whose artifact is already fresh is skipped, so a re-run regenerates only stale work.
- LLM steps allow 3 attempts with backoff from 5 s to 60 s, a 240 s attempt timeout and a 20 min deadline.
- Each step's provider calls go through a `MeteredLLMClient` scoped to `(organization, project, user, run, task, attempt)`.
- The approval gate:
  - is skipped if the snapshot is not ready for planning (the run completes and reports `approval: not_ready`);
  - passes only for an existing approval bound to the snapshot's id and hash;
  - otherwise waits, and a person decides through the API.

**`engineering_plan@1`**

- The run is bound to `(snapshot id, version, sha256)` at creation, after `accept_snapshot` succeeds.
- The `plan` task calls `accept_snapshot` again, so approval, hash, readiness and currency are verified at execution time.
- It then registers a deterministic plan artifact (`engineering-plan.json`, with `plan_sha256`) in the artifact registry.

## Error codes (task `error_code`)

| Code | Meaning | Retryable |
|---|---|---|
| `PROVIDER_TIMEOUT`, `PROVIDER_RATELIMIT`, `PROVIDER_UNAVAILABLE` | Transient provider failure | yes |
| `PROVIDER_CONFIGURATION`, `PROVIDER_AUTHENTICATION`, `PROVIDER_REQUEST`, `PROVIDER_RESPONSE` | Provider refused or misconfigured | no |
| `INVALID_AI_OUTPUT` | Output failed schema or semantic validation (raw output never stored) | yes |
| `NO_BUDGET_CONFIGURED`, `BUDGET_EXHAUSTED`, `PROVIDER_COST_UNKNOWN`, `TASK_TOKEN_CAP`, `RUN_TOKEN_CAP`, `RESERVATION_UNAVAILABLE` | Usage ledger denied the attempt (no provider call) | no |
| `PRECONDITION_FAILED` | Missing input (e.g. no idea) | no |
| `SPEC_<code>` | `accept_snapshot` rejected the snapshot at execution | no |
| `HANDLER_ERROR` | Unexpected exception (details logged, never returned) | no |
| `ATTEMPT_TIMEOUT`, `DEADLINE_EXCEEDED`, `LEASE_EXPIRED_EXHAUSTED` | Engine limits | timeout yes; others no |
| `UPSTREAM_FAILED`, `UPSTREAM_SKIPPED`, `RUN_CANCELLED`, `GATE_SKIPPED`, `REJECTED` | Graph outcomes | n/a |

When retries are exhausted, the task keeps its real code and its message says how many attempts were used.

## Running workers

```bash
python -m src.workflows.worker                     # --worker-id, --lease-seconds (60), --poll-interval (1.0)
docker compose up worker                           # same image, same command
```

Run as many replicas as needed. They coordinate only through the database. Workers stop cleanly on SIGINT or SIGTERM after their current task, and the lease of an interrupted task expires and is recovered.

## Not in Phase 3

- No code generation or execution: the sandbox contract exists, a runner does not.
- No agent runtime (Phase 4).
- No external queue; PostgreSQL is the queue.
