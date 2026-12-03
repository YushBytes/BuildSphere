# Boom Orchestration Engine

> Built on the historical `phase-2-boom-engine` branch (the *earlier*
> development sequence — not roadmap Phase 2) and integrated and hardened
> in roadmap Phase 1. Roadmap Phase 3 evolves it further; see
> [`ROADMAP.md`](../roadmap/ROADMAP.md). References below to "Phase 2" mean that
> historical branch; "Phase 3" in older text means the future sandbox work.

Boom turns a user's business intent into a durable, observable execution
run by chaining the existing AI/ML sub-service (intent parser, Figma
classifier, code generator — all Phase 0, untouched) through discrete,
retryable, persisted stages.

```
USER INTENT
    |
CREATE RUN (PENDING)               src/boom/services/runs_service.py
    |
QUEUE (the boom_runs table itself)  src/boom/queue/
    |
WORKER claims + drives the run      src/boom/workers/
    |
EXECUTE STAGE -> PERSIST -> EVENT   src/boom/workers/executor.py
    |         (repeat per stage)
FINAL RUN STATUS (DONE/FAILED/CANCELLED)
```

## 1. Scope — what Phase 2 does and does not do

Implemented: a durable run/stage/event schema, an explicit state machine,
four wired stages (intent / figma / generate / validate-stub), a
database-backed queue + worker, bounded exponential-backoff retries,
idempotent run creation, cooperative cancellation, persisted events with a
polling SSE stream, and Platform API endpoints — all behind the existing
Phase 0/1 authorization and API-key boundary.

**Phase 2 explicitly does NOT**: provision any real service (Stripe,
Google OAuth, SendGrid, Vercel/AWS, ...), run a real isolated build/assembly
sandbox, perform real self-healing, or deploy anything. `ValidateStage`
(`src/boom/stages/validate_stage.py`) is an explicit stub that always
returns `{"status": "stubbed", "ready_for_phase_3": true}` — Phase 3
replaces its `execute()` body, not its contract.

## 2. Module layout

```
src/boom/
    models/          BoomRun, BoomStage, BoomEvent (SQLAlchemy, same Base as Phase 1)
    schemas/          Pydantic request/response models for the Platform API
    repositories/      the only layer that touches Session (runs/stages/events)
    state_machine/     the single place BoomRun.status is allowed to change
    stages/            the stage contract + 4 concrete stages + allowlisted registry
    services/           planner (deterministic plan + dependency validation),
                        runs_service (create/list/cancel), job_sync, retry backoff
    queue/               the Queue abstraction + the DatabaseQueue implementation
    workers/             RunExecutor (drives one run) + Worker (claims + loops)
    events/               the only place BoomEvent rows are constructed (secret-scrubbed)
    exceptions.py
```

Platform API endpoints live in `src/platform/api/runs.py`, following the
same convention as every other Phase 1 router (thin, no SQL, authorization
via `src/platform/api/deps.py`).

## 3. The Run model

A `BoomRun` is backed 1:1 by a Phase 1 `Job` row (`job_id`) — creating a
run creates a `type="boom_run"` Job, and the run's coarse-grained status
is mirrored onto that Job (`src/boom/services/job_sync.py`) so Job's
existing lifecycle/audit surface keeps working without knowing Boom
exists. `BoomStage` carries the fine-grained per-stage detail Job was
never meant to hold; `BoomEvent` is the append-only history.

Every run persists: `input` (the raw request), `plan` (the deterministic
execution plan, enriched with resolved plugins after the intent stage),
`result` (the aggregated per-stage output once DONE), `error`,
`idempotency_key`, and full `started_at`/`completed_at` timestamps — a
completed run remains fully inspectable without re-deriving anything.

## 4. State machine

`src/boom/state_machine/transitions.py` is the *only* place `BoomRun.status`
is assigned. States: `PENDING -> PLANNING -> ASSEMBLING -> BUILDING ->
VALIDATING -> DONE`, with `FAILED`/`CANCELLED` reachable from any active
state. `HEALING`/`DEPLOYING` are modeled in the enum and transition table
(so a future phase doesn't need another migration) but are **unreachable**
in Phase 2 — no stage or planner code path ever requests them.

Each of the four Phase 2 stages runs under one specific state
(`src/boom/stages/registry.py:STAGE_RUN_STATE`): intent→PLANNING,
figma→ASSEMBLING, generate→BUILDING, validate→VALIDATING.

## 5. Stages

Each stage implements `build_input()` (derive its input deterministically
from the run + prior stage outputs) and `execute()` (do the work, raising
`StageExecutionError(retryable=...)` on failure). Stages are resolved
through an **allowlisted registry** keyed by a closed `StageName` DB enum
— there is no dynamic dispatch (`getattr`/`eval`/`importlib`) anywhere a
user- or LLM-controlled string could reach arbitrary code.

- **Intent** — calls the existing `src.intent_parser.parser.parse_intent`
  unchanged.
- **Figma** — calls the existing `classify_figma_file` when
  `figma_tags` were supplied; otherwise the stage is marked **SKIPPED**
  (not failed).
- **Generate** — calls the existing `generate_project`, using the intent
  stage's manifest and (if not skipped) the figma stage's tag
  classifications. Its output is whatever that function already
  contracts to return — Phase 2 makes no claim the result is
  production-ready, and does not build a sandbox around it.
- **Validate** — an explicit stub (see Section 1).

## 6. Planning and dependency validation

Plugin selection in this codebase is LLM-derived (`manifest.plugins`
comes out of the intent parser), so plugin resolution cannot happen
before the intent stage runs. Planning is therefore split in two:

1. `build_initial_plan()` — pure and deterministic, called at
   run-creation time, before any stage executes: normalizes the input and
   decides which stages will run/skip.
2. `resolve_plugins()` — called by the executor immediately after the
   intent stage succeeds, against the Phase 1 Plugin Registry (the single
   source of truth — no second plugin catalog). Detects: unknown plugin,
   inactive plugin, duplicate plugin, malformed manifest, missing
   dependency, and incompatible combination. The dependency/incompatible
   checks read an extensible `depends_on` / `incompatible_with` list from
   `Plugin.manifest` — the current registry doesn't populate these yet,
   but the contract is ready for when it does, rather than hardcoding a
   dependency tree that doesn't exist in the data.

A validation failure here fails the run immediately (non-retryable) —
the generate/validate stages never run.

## 7. Queue and worker

**Choice: the `boom_runs` table itself is the queue**, claimed via a
compare-and-swap `UPDATE ... WHERE locked_by IS NULL OR locked_at < stale`
(`src/boom/repositories/runs.py:claim_next`), behind a `Queue`
abstraction (`src/boom/queue/base.py`) so callers never depend on the
concrete mechanism.

**Why not Redis/RQ/Celery/Temporal**: this project has no queue/broker
dependency today, Postgres already holds every run's durable state, and a
DB-backed claim gives crash-safe, at-least-once execution with zero new
infrastructure. If throughput ever outgrows polling a table, swap
`DatabaseQueue` for a Redis/RQ-backed class behind the same interface —
no caller changes.

The worker is a separate process, not FastAPI startup code:

```bash
python -m src.boom.workers.worker
```

Environment: `BOOM_WORKER_POLL_INTERVAL_SECONDS` (default 2.0),
`BOOM_WORKER_STALE_LOCK_SECONDS` (default 120).

**Leases** (`src/boom/workers/lease.py`). A claim is a lease, not a
one-off lock:

- while a stage executes, a heartbeat thread (its own DB session) renews
  `locked_at` every `stale/3` seconds, so a healthy long-running stage is
  never reclaimed by another worker;
- the lease is re-checked before each step and **before a stage's outcome
  is written**; a worker that lost its claim (e.g. it was paused past the
  stale timeout) rolls back and abandons the run to its new owner instead
  of overwriting it;
- a worker releases only its own lock (`release_lock(worker_id=...)`).

Every LLM request carries a timeout (`LLM_REQUEST_TIMEOUT_SECONDS`,
default 60), so a hung provider call fails (and is retried) rather than
holding a stage — and its lease — forever.

## 8. Retries

Each stage tracks `attempt_count` / `max_attempts` / `last_error` /
`next_retry_at`. A `StageExecutionError(retryable=True)` (the default —
covers transient LLM/network failures) gets bounded exponential backoff
(`src/boom/services/retry.py`: `base * 2^(attempt-1)`, capped at 60s,
both configurable). `retryable=False` (e.g. a missing manifest) fails the
run immediately. Exhausting `max_attempts` fails the run. An
`UnsafePathError` from the code generator's writer is non-retryable.

## 9. Idempotency

`(project_id, idempotency_key)` is a database unique constraint. Multiple
runs with no key are always distinct (NULL != NULL in a unique
constraint); the same key returns the existing run instead of creating a
duplicate. A race between two concurrent requests with the same key is
resolved by catching the constraint violation and re-fetching — the loser
never creates a duplicate row.

## 10. Cancellation

Cooperative, not forcible: `POST .../cancel` only sets
`cancellation_requested_at`. The executor checks it at the top of its
loop, before starting the next stage — the in-flight stage always finishes
(or exits on its own) before the run is marked `CANCELLED`; remaining
`PENDING` stages are marked `CANCELLED` too. Cancelling an already-terminal
run returns `409 Conflict`. Requesting cancellation also clears
`next_wake_at`, so a run waiting out a retry backoff is claimed and
cancelled immediately instead of after the backoff expires.

## 11. Events and the events API

Every meaningful transition is a persisted, append-only `BoomEvent`
(`RUN_CREATED`, `RUN_STARTED`, `PLAN_CREATED`, `STAGE_QUEUED/STARTED/
SUCCEEDED/FAILED/RETRYING/SKIPPED/RECOVERED`, `RUN_CANCEL_REQUESTED`,
`RUN_CANCELLED`, `RUN_SUCCEEDED`, `RUN_FAILED`). `src/boom/events/emitter.py`
is the *only* place event rows are constructed, and it scrubs a forbidden-key
list (mirroring `src/platform/services/audit.py`) — no API key, token,
password, or secret can ever land in a payload. `emit()` commits
immediately (not just flushes) so a terminal event is never left in an
uncommitted transaction that a later crash could silently roll back.

`GET /platform/projects/{project_id}/runs/{run_id}/events` streams the
persisted history as SSE, bounded-polling the database (short sleep,
capped iteration count) rather than a live push — the DB is the source of
truth, and this keeps Boom from needing a pub/sub layer. Each connection
polls for about 2 seconds. To keep watching a still-running run, a client
reconnects with a cursor — `?after=<last seq>` or the standard
`Last-Event-ID` header that `EventSource` sends automatically (each SSE
message's `id:` is the event `seq`) — and receives only newer events.

## 12. Platform API

All under the existing `X-API-Key` + `X-User-Id`/org-project-authorization
stack (nothing new here — see the Phase 1 README):

```
POST   /platform/projects/{project_id}/runs                    create (idempotent)
GET    /platform/projects/{project_id}/runs                    list
GET    /platform/projects/{project_id}/runs/{run_id}            detail
POST   /platform/projects/{project_id}/runs/{run_id}/cancel      request cancellation
GET    /platform/projects/{project_id}/runs/{run_id}/events      SSE event stream
```

Creating a run only ever inserts a `PENDING` row — it does not execute
anything inline. Stage execution happens out-of-band in the worker
process (Section 7).

## 13. Crash recovery and execution semantics

**Boom guarantees at-least-once stage execution, not exactly-once.**

Every durable checkpoint is written *before* the next external call: a
stage is marked `RUNNING` with `attempt_count` already incremented, and
committed, before `stage.execute()` runs. If the worker process dies
mid-`execute()`, the row is left `RUNNING` with the attempt already
counted and the run's lock eventually goes stale
(`BOOM_WORKER_STALE_LOCK_SECONDS`). Recovery does **not** special-case
this: the executor's "next stage to run" selection treats `RUNNING` the
same as `PENDING` — the next worker to claim the run simply re-executes
it (emitting a `STAGE_RECOVERED` event first). If the stage has already
used all `max_attempts` — i.e. it was interrupted on every attempt, as a
stage that kills its worker would be — it is failed **without** being
executed again, so such a stage cannot crash workers indefinitely.

This means a stage's side effects must tolerate being repeated —
`GenerateStage` writes to its run's own directory
(`WORKSPACE_ROOT/boom-run-<run_id>`), so a repeat rewrites only that
run's output; this is not proven transactionally. Leases prevent two
*live* workers from executing the same stage concurrently; they do not
make execution exactly-once. Tested in
`tests/platform/test_boom_executor.py::test_crash_recovery_resumes_a_stage_left_running`
and `..._respects_max_attempts`, plus
`test_stage_that_kills_the_worker_is_bounded_by_max_attempts` and
`tests/platform/test_boom_lease.py`.

## 14. Local development

```bash
# apply the schema (adds boom_runs / boom_stages / boom_events on top of Phase 1)
alembic upgrade head

# run the API (unchanged from Phase 1)
python api.py

# run a worker in a second terminal
python -m src.boom.workers.worker
```

No new environment variables are required beyond Phase 1's `DATABASE_URL`
and `API_KEY`; `BOOM_WORKER_POLL_INTERVAL_SECONDS` /
`BOOM_WORKER_STALE_LOCK_SECONDS` are optional worker tuning knobs
(Section 7).

## 15. Known limitations

- The events SSE endpoint is bounded-polling, not a live push — clients
  reconnect with a cursor (Section 11).
- `GenerateStage` writes template-generated files (paths contained, one
  directory per run) but nothing is built or executed — `ValidateStage`
  is an explicit stub until the Assembly Sandbox and Quality Guardian.
- The pipeline is a fixed linear sequence of four stages; no DAG plans,
  approvals, pause/resume, budgets, or metrics/tracing yet (roadmap
  Phase 3).
- Reusing an idempotency key with a *different* payload silently returns
  the original run rather than rejecting the request.
- A stage that is already running is not interrupted by cancellation.
- Dependency/incompatibility validation reads `depends_on` /
  `incompatible_with` from `Plugin.manifest`, but the current registry
  (seeded from `PLUGIN_BLUEPRINTS`) never populates them — the contract
  is exercised in tests via directly-mutated plugin rows, not by any
  currently-registered plugin.
- Execution is at-least-once, not exactly-once (Section 13).
- `HEALING` / `DEPLOYING` states exist in the schema/enum for forward
  compatibility but are inert in Phase 2.
