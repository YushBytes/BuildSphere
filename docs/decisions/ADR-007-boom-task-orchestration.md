# ADR-007: Boom as a durable, generic task orchestration engine

- **Status:** Accepted (2026-12-03)
- **Context:** The Phase 1 Boom runner executed one fixed four-stage pipeline with run-level claims. Phase 3 needs Intelligence generation, planning and, later, agent and sandbox work to run off the API process, survive crashes, run concurrently on several workers, and be cancelled and resumed. All of this must happen without a second infrastructure dependency before one is justified.

## Decision

A generic engine in `src/boom/engine/`, persisted in PostgreSQL (SQLite for development and tests):

- **Model** (migration `b3c4d5e6f7a8`):
  - `boom_workflow_runs`, `boom_tasks`, `boom_task_dependencies`, `boom_task_attempts`, `boom_workflow_events`;
  - statuses are strings governed by explicit transition tables (`states.py`), never database enums.
- **Workflows are data**: a `WorkflowDefinition` (type, version, tasks with dependencies, attempts and timeouts) is registered in a `Registry` together with versioned handlers.
  - Definitions are validated at registration: unique keys, known dependencies, no cycles, positive limits, every handler present.
  - Nothing is resolved from client input.
- **Dependencies** carry a condition:
  - `succeeded`: the dependent is skipped when upstream is skipped;
  - `completed`: succeeded or skipped both satisfy it;
  - an upstream failure or cancellation cancels its dependents (`UPSTREAM_FAILED`).
- **Task states:** `pending → ready → claimed → running → succeeded | failed | retry_wait | cancel_requested → cancelled`, plus `skipped` and `waiting_approval` for gates.
- **Run status** is derived from task statuses only (`pending`, `running`, `waiting_approval`, `cancelling`, `completed`, `failed`, `cancelled`), independent of task types.
- **One lock order:** every mutation first `UPDATE`s its run row (a row lock on PostgreSQL, the write lock on SQLite). Events take a gapless per-run sequence from `event_seq` under that lock, so they are totally ordered per run and committed in order.
- **Handlers run outside any transaction.** Independent tasks run concurrently on different workers.
- **Claims are task-level leases with fencing tokens:**
  - heartbeats renew the lease (every lease/3);
  - a completion from a stale owner or token is discarded;
  - an expired lease is recovered and the lost attempt is recorded;
  - a task that has used every attempt fails (`LEASE_EXPIRED_EXHAUSTED`) instead of running again.
- **Retries and deadlines:**
  - attempts are bounded;
  - backoff is exponential with jitter (`[base·2ⁿ⁻¹/2, base·2ⁿ⁻¹]`, capped);
  - the total deadline is checked at claim time and before any retry is scheduled;
  - the per-attempt timeout sets a cooperative stop signal;
  - a failure that exhausts its retries keeps its real error code.
- **Cancellation is durable and cooperative:**
  - queued work is cancelled at once;
  - running tasks move to `cancel_requested`, observe it through heartbeats and `TaskContext.raise_if_cancelled()` / `should_stop()`, and end `cancelled`;
  - late results are discarded.
- **Resume** re-runs only failed, cancelled and upstream-skipped tasks, with a fresh attempt budget. Succeeded tasks never run again.
- **Delivery is at-least-once**, so handlers must be idempotent. The Intelligence handlers reuse an artifact an earlier attempt of the same task already stored (`producer_task_id`).
- **Idempotent creation:** `(project, Idempotency-Key)` is unique. Replaying a key with the same request hash returns the original run; a different request is a conflict.
- **Gates** (`mode="gate"`) never occupy a worker. When their dependencies are satisfied they decide `wait`, `pass` or `skip`, and `resolve_gate()` completes them.

## Alternatives considered

- **Celery, RQ or Redis Streams:** adds infrastructure and splits state between the broker and the database. We need transactional coupling between task state, events and domain writes more than broker throughput.
- **Temporal:** the right shape, but a heavy operational dependency at this stage. The engine's model (definitions, activities, leases, deterministic replay of state) keeps that migration open.
- **`SELECT … FOR UPDATE SKIP LOCKED` without the run-row lock:** faster claims, but no total order of events per run and harder reasoning about concurrent completions. Throughput is not the constraint yet. Revisit when it is.

## Consequences

- Workers scale horizontally against one database. Claim throughput is bounded by run-row contention within a run, not across runs.
- Handlers must be idempotent and must check `should_stop()` around long or billable operations.
- Legacy `boom_runs` / `boom_stages` / `boom_events` remain as read-only history (ADR-010).
