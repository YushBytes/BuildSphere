"""
Boom task engine: run creation, scheduling, claims, leases, completion,
retries, deadlines, cancellation, resume and events.

Concurrency model (ADR-007):
- Every mutation starts with `lock_run()`: an UPDATE of the run row. On
  PostgreSQL that is a row lock held to commit; on SQLite it takes the
  database write lock. All later reads happen under that lock, so the
  read-check-write sequences below are atomic, there is one lock order
  (run, then its tasks), and per-run event sequence numbers are gapless and
  commit in order.
- Handlers execute OUTSIDE any transaction. Independent tasks of one run
  can therefore execute concurrently on different workers; only their short
  state transitions serialize.
- A claim carries a fencing token. Completion is accepted only from the
  current lease owner with the current token, so a worker whose lease
  expired (and whose task was reclaimed) can never overwrite the new
  attempt's outcome. Execution is at-least-once; handlers must be idempotent
  for a given task (see src/workflows for how Intelligence handlers reuse
  outputs committed by an earlier attempt).
"""

import json
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.intelligence.contracts import sha256_hex

from . import states as S
from .models import Task, TaskAttempt, TaskDependency, WorkflowEvent, WorkflowRun
from .registry import Registry, TaskContext, TaskFailure, TaskOutcome, TaskSuspended

logger = logging.getLogger("buildsphere.boom.engine")

MAX_RESULT_BYTES = 64 * 1024
MAX_EVENT_PAYLOAD_BYTES = 4 * 1024
CLAIM_CANDIDATES = 20
FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {
        "password",
        "hashed_password",
        "secret",
        "secret_ref",
        "api_key",
        "token",
        "access_token",
        "refresh_token",
        "client_secret",
        "gemini_api_key",
        "authorization",
        "prompt",
        "raw_output",
    }
)


class RunNotFound(LookupError):
    pass


class RunConflict(ValueError):
    """An idempotency key was reused with different input."""


class InvalidRunState(ValueError):
    pass


@dataclass(frozen=True)
class Claim:
    task_id: str
    run_id: str
    worker_id: str
    fencing_token: int
    attempt_id: str
    attempt_number: int


def utcnow() -> datetime:
    return datetime.now(UTC)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes for timezone columns; everything is stored in UTC."""
    if dt is None or dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=UTC)


# ── Locking and events ─────────────────────────────────────────────────────


def lock_run(db: Session, run_id: str, now: datetime) -> WorkflowRun:
    result = db.execute(update(WorkflowRun).where(WorkflowRun.id == run_id).values(updated_at=now))
    if result.rowcount != 1:
        db.rollback()
        raise RunNotFound(run_id)
    run = db.get(WorkflowRun, run_id, populate_existing=True)
    assert run is not None
    return run


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[redacted]" if str(k).lower() in FORBIDDEN_PAYLOAD_KEYS else _scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def emit(
    db: Session, run_id: str, event_type: str, *, actor: str, task_id: str | None = None, payload: dict | None = None
) -> WorkflowEvent:
    """Appends an event under the run lock; seq is the run's next gapless number."""
    safe = _scrub(dict(payload or {}))
    if len(json.dumps(safe, default=str)) > MAX_EVENT_PAYLOAD_BYTES:
        safe = {"truncated": True}
    seq = db.execute(
        update(WorkflowRun)
        .where(WorkflowRun.id == run_id)
        .values(event_seq=WorkflowRun.event_seq + 1)
        .returning(WorkflowRun.event_seq)
    ).scalar_one()
    event = WorkflowEvent(run_id=run_id, seq=seq, task_id=task_id, event_type=event_type, actor=actor, payload=safe)
    db.add(event)
    db.flush()
    return event


def events_after(db: Session, run_id: str, after_seq: int, limit: int = 500) -> list[WorkflowEvent]:
    return list(
        db.execute(
            select(WorkflowEvent)
            .where(WorkflowEvent.run_id == run_id, WorkflowEvent.seq > after_seq)
            .order_by(WorkflowEvent.seq)
            .limit(limit)
        ).scalars()
    )


# ── Run creation ───────────────────────────────────────────────────────────


def request_hash(workflow_type: str, version: int, run_input: dict, snapshot_sha: str | None) -> str:
    return sha256_hex({"workflow": workflow_type, "version": version, "input": run_input, "snapshot": snapshot_sha})


def create_run(
    db: Session,
    registry: Registry,
    *,
    project_id: str,
    organization_id: str,
    workflow_type: str,
    version: int | None = None,
    run_input: dict | None = None,
    actor_id: str | None,
    idempotency_key: str | None = None,
    snapshot: tuple[str, int, str] | None = None,
    now: datetime | None = None,
) -> tuple[WorkflowRun, bool]:
    """
    Creates a run and its task graph from a registered workflow. With an
    idempotency key, the same request returns the existing run (created=False);
    the same key with different input raises RunConflict.
    """
    now = now or utcnow()
    definition = registry.get_workflow(workflow_type, version)
    normalized = dict(run_input or {})
    if definition.input_model is not None:
        normalized = definition.input_model.model_validate(normalized).model_dump(mode="json")
    rhash = request_hash(definition.workflow_type, definition.version, normalized, snapshot[2] if snapshot else None)

    def existing_or_conflict() -> tuple[WorkflowRun, bool] | None:
        if idempotency_key is None:
            return None
        found = db.execute(
            select(WorkflowRun).where(
                WorkflowRun.project_id == project_id, WorkflowRun.idempotency_key == idempotency_key
            )
        ).scalar_one_or_none()
        if found is None:
            return None
        if found.request_sha256 != rhash:
            raise RunConflict("This idempotency key was already used with a different request.")
        return found, False

    if (hit := existing_or_conflict()) is not None:
        return hit

    run = WorkflowRun(
        project_id=project_id,
        organization_id=organization_id,
        workflow_type=definition.workflow_type,
        workflow_version=definition.version,
        status=S.RUN_PENDING,
        input=normalized,
        spec_snapshot_id=snapshot[0] if snapshot else None,
        spec_snapshot_version=snapshot[1] if snapshot else None,
        spec_snapshot_sha256=snapshot[2] if snapshot else None,
        idempotency_key=idempotency_key,
        request_sha256=rhash,
        created_by=actor_id,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if (hit := existing_or_conflict()) is not None:
            return hit
        raise

    by_key: dict[str, Task] = {}
    for spec in definition.tasks:
        task = Task(
            run_id=run.id,
            project_id=project_id,
            key=spec.key,
            task_type=spec.task_type,
            task_version=spec.version,
            status=S.PENDING,
            input=dict(spec.input),
            max_attempts=spec.max_attempts,
            attempt_budget=spec.max_attempts,
            attempt_timeout_seconds=spec.attempt_timeout_seconds,
            total_timeout_seconds=spec.total_timeout_seconds,
            retry_base_seconds=spec.retry_base_seconds,
            retry_cap_seconds=spec.retry_cap_seconds,
        )
        db.add(task)
        by_key[spec.key] = task
    db.flush()
    for spec in definition.tasks:
        for dep, condition in spec.depends_on:
            db.add(TaskDependency(task_id=by_key[spec.key].id, depends_on_id=by_key[dep].id, condition=condition))
    db.flush()
    actor = f"user:{actor_id}" if actor_id else "system"
    emit(
        db,
        run.id,
        "RUN_CREATED",
        actor=actor,
        payload={
            "workflow": definition.workflow_type,
            "version": definition.version,
            "snapshot_version": run.spec_snapshot_version,
        },
    )
    advance(db, registry, run, now)
    db.commit()
    db.refresh(run)
    return run, True


# ── Scheduling ─────────────────────────────────────────────────────────────


def _dependencies(db: Session, task_ids: list[str]) -> dict[str, list[tuple[str, str]]]:
    rows = db.execute(select(TaskDependency).where(TaskDependency.task_id.in_(task_ids))).scalars()
    deps: dict[str, list[tuple[str, str]]] = {t: [] for t in task_ids}
    for row in rows:
        deps[row.task_id].append((row.depends_on_id, row.condition))
    return deps


def _finish(
    db: Session,
    run: WorkflowRun,
    task: Task,
    target: str,
    now: datetime,
    *,
    event: str,
    code: str | None = None,
    message: str | None = None,
    actor: str = "engine",
) -> None:
    S.transition_task(task, target)
    task.error_code, task.error_message = code, message
    if target in S.TERMINAL:
        task.completed_at = now
        task.lease_owner, task.lease_expires_at = None, None
    emit(
        db, run.id, event, actor=actor, task_id=task.id, payload={"task": task.key, **({"code": code} if code else {})}
    )


def advance(db: Session, registry: Registry, run: WorkflowRun, now: datetime) -> None:
    """Promotes pending tasks whose dependencies are resolved and recomputes the run status. Caller holds the lock."""
    tasks = list(
        db.execute(select(Task).where(Task.run_id == run.id).execution_options(populate_existing=True)).scalars()
    )
    by_id = {t.id: t for t in tasks}
    deps = _dependencies(db, list(by_id))
    changed = True
    while changed:
        changed = False
        for task in tasks:
            if task.status != S.PENDING:
                continue
            if run.cancel_requested_at is not None:
                _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="RUN_CANCELLED")
                changed = True
                continue
            upstream = [(by_id[d].status, cond) for d, cond in deps[task.id]]
            if any(s in (S.FAILED, S.CANCELLED) for s, _ in upstream):
                _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="UPSTREAM_FAILED")
                changed = True
            elif any(s == S.SKIPPED and cond == "succeeded" for s, cond in upstream):
                _finish(db, run, task, S.SKIPPED, now, event="TASK_SKIPPED", code="UPSTREAM_SKIPPED")
                changed = True
            elif all(s == S.SUCCEEDED or (s == S.SKIPPED and cond == "completed") for s, cond in upstream):
                handler = registry.get_handler(task.task_type, task.task_version)
                if handler.mode == "gate":
                    decision = handler.evaluate(db, run, task)
                    if decision.action == "wait":
                        S.transition_task(task, S.WAITING_APPROVAL)
                        emit(
                            db,
                            run.id,
                            "TASK_WAITING_APPROVAL",
                            actor="engine",
                            task_id=task.id,
                            payload={"task": task.key},
                        )
                    elif decision.action == "skip":
                        _finish(
                            db,
                            run,
                            task,
                            S.SKIPPED,
                            now,
                            event="TASK_SKIPPED",
                            code="GATE_SKIPPED",
                            message=decision.reason,
                        )
                    else:  # "pass": the gate condition already holds
                        S.transition_task(task, S.WAITING_APPROVAL)
                        _finish(db, run, task, S.SUCCEEDED, now, event="TASK_SUCCEEDED", message=decision.reason)
                else:
                    S.transition_task(task, S.READY)
                    task.next_attempt_at = now
                    task.deadline_at = now + timedelta(seconds=task.total_timeout_seconds)
                    emit(db, run.id, "TASK_READY", actor="engine", task_id=task.id, payload={"task": task.key})
                changed = True
    new_status = S.derive_run_status(run, [t.status for t in tasks])
    if new_status != run.status:
        run.status = new_status
        if new_status in S.RUN_TERMINAL:
            run.completed_at = now
            failed = next((t for t in tasks if t.status == S.FAILED), None)
            if failed is not None:
                run.error_code, run.error_message = failed.error_code, f"task {failed.key} failed"
        emit(db, run.id, f"RUN_{new_status.upper()}", actor="engine", payload={"status": new_status})
        if new_status in S.RUN_TERMINAL:
            for hook in registry.run_finished_hooks():
                try:
                    hook(db, run)
                except Exception:  # noqa: BLE001 — a hook must never break the engine's transaction
                    logger.exception("run-finished hook failed for run %s", run.id)


# ── Claims and leases ──────────────────────────────────────────────────────


def _claimable_ids(db: Session, now: datetime) -> list[tuple[str, str]]:
    stmt = (
        select(Task.id, Task.run_id)
        .where(
            or_(
                Task.status == S.READY,
                (Task.status == S.RETRY_WAIT) & (Task.next_attempt_at <= now),
                Task.status.in_(list(S.IN_FLIGHT)) & (Task.lease_expires_at < now),
            )
        )
        .order_by(Task.next_attempt_at, Task.created_at)
        .limit(CLAIM_CANDIDATES)
    )
    return [(r[0], r[1]) for r in db.execute(stmt).all()]


def claim_next(
    db: Session, registry: Registry, *, worker_id: str, lease_seconds: int, now: datetime | None = None
) -> Claim | None:
    """
    Atomically claims the next runnable task (ready, due for retry, or whose
    worker's lease expired). Expired leases are recovery: the lost attempt is
    recorded, and a task that already used every attempt fails instead of
    running again. Deadlines and cancellation are enforced here too.
    """
    now = now or utcnow()
    candidates = _claimable_ids(db, now)
    db.rollback()
    for task_id, run_id in candidates:
        try:
            run = lock_run(db, run_id, now)
        except RunNotFound:
            continue
        task = db.get(Task, task_id, populate_existing=True)
        if task is None:
            db.rollback()
            continue
        lease_expires, next_attempt = aware(task.lease_expires_at), aware(task.next_attempt_at)
        expired = task.status in S.IN_FLIGHT and lease_expires is not None and lease_expires < now
        due = task.status == S.READY or (
            task.status == S.RETRY_WAIT and next_attempt is not None and next_attempt <= now
        )
        if not (expired or due):
            db.rollback()  # someone else got it first
            continue
        if expired:
            lost = _current_attempt(db, task)
            if lost is not None and lost.status in ("claimed", "running"):
                lost.status, lost.finished_at, lost.error_code = "lost", now, "LEASE_EXPIRED"
            emit(
                db,
                run.id,
                "TASK_LEASE_EXPIRED",
                actor="engine",
                task_id=task.id,
                payload={"task": task.key, "worker": task.lease_owner, "attempt": task.attempt_count},
            )
            if task.status == S.CANCEL_REQUESTED or run.cancel_requested_at is not None:
                _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="RUN_CANCELLED")
                advance(db, registry, run, now)
                db.commit()
                continue
            if task.attempt_count >= task.max_attempts:
                _finish(
                    db,
                    run,
                    task,
                    S.FAILED,
                    now,
                    event="TASK_FAILED",
                    code="LEASE_EXPIRED_EXHAUSTED",
                    message="every allowed attempt was interrupted (worker crash or lost lease)",
                )
                advance(db, registry, run, now)
                db.commit()
                continue
        elif run.cancel_requested_at is not None:
            _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="RUN_CANCELLED")
            advance(db, registry, run, now)
            db.commit()
            continue
        deadline = aware(task.deadline_at)
        if deadline is not None and now >= deadline:
            _finish(
                db,
                run,
                task,
                S.FAILED,
                now,
                event="TASK_FAILED",
                code="DEADLINE_EXCEEDED",
                message="the task's total deadline passed",
            )
            advance(db, registry, run, now)
            db.commit()
            continue

        S.transition_task(task, S.CLAIMED)
        task.attempt_count += 1
        task.fencing_token += 1
        task.lease_owner, task.lease_expires_at = worker_id, now + timedelta(seconds=lease_seconds)
        task.next_attempt_at = None
        attempt = TaskAttempt(
            task_id=task.id,
            attempt_number=task.attempt_count,
            fencing_token=task.fencing_token,
            worker_id=worker_id,
            status="claimed",
            started_at=now,
        )
        db.add(attempt)
        if run.started_at is None:
            run.started_at = now
        db.flush()
        emit(
            db,
            run.id,
            "TASK_CLAIMED",
            actor=f"worker:{worker_id}",
            task_id=task.id,
            payload={"task": task.key, "attempt": task.attempt_count, "recovered": expired},
        )
        advance(db, registry, run, now)
        db.commit()
        return Claim(
            task_id=task.id,
            run_id=run.id,
            worker_id=worker_id,
            fencing_token=task.fencing_token,
            attempt_id=attempt.id,
            attempt_number=task.attempt_count,
        )
    return None


def _current_attempt(db: Session, task: Task) -> TaskAttempt | None:
    return db.execute(
        select(TaskAttempt).where(TaskAttempt.task_id == task.id, TaskAttempt.attempt_number == task.attempt_count)
    ).scalar_one_or_none()


def _holds(task: Task, claim: Claim) -> bool:
    return (
        task.lease_owner == claim.worker_id and task.fencing_token == claim.fencing_token and task.status in S.IN_FLIGHT
    )


def start(db: Session, claim: Claim, now: datetime | None = None) -> bool:
    now = now or utcnow()
    run = lock_run(db, claim.run_id, now)
    task = db.get(Task, claim.task_id, populate_existing=True)
    if task is None or not _holds(task, claim) or task.status != S.CLAIMED:
        db.rollback()
        return False
    S.transition_task(task, S.RUNNING)
    task.started_at = task.started_at or now
    attempt = db.get(TaskAttempt, claim.attempt_id)
    if attempt is not None:
        attempt.status = "running"
    emit(
        db,
        run.id,
        "TASK_STARTED",
        actor=f"worker:{claim.worker_id}",
        task_id=task.id,
        payload={"task": task.key, "attempt": claim.attempt_number},
    )
    db.commit()
    return True


def renew_lease(db: Session, claim: Claim, *, lease_seconds: int, now: datetime | None = None) -> tuple[bool, bool]:
    """Extends the lease if still held. Returns (still_held, cancellation_requested)."""
    now = now or utcnow()
    result = db.execute(
        update(Task)
        .where(
            Task.id == claim.task_id,
            Task.lease_owner == claim.worker_id,
            Task.fencing_token == claim.fencing_token,
            Task.status.in_(list(S.IN_FLIGHT)),
        )
        .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
    )
    db.commit()
    row = db.execute(
        select(Task.cancel_requested_at, WorkflowRun.cancel_requested_at)
        .join(WorkflowRun, WorkflowRun.id == Task.run_id)
        .where(Task.id == claim.task_id)
    ).one_or_none()
    db.rollback()
    cancelled = bool(row and (row[0] is not None or row[1] is not None))
    return result.rowcount == 1, cancelled


def backoff_seconds(task: Task, rng: random.Random) -> float:
    delay = min(task.retry_cap_seconds, task.retry_base_seconds * (2 ** max(task.attempt_count - 1, 0)))
    return delay * (0.5 + 0.5 * rng.random())  # jitter in [delay/2, delay] avoids synchronized retries


def complete(
    db: Session,
    registry: Registry,
    claim: Claim,
    *,
    outcome: TaskOutcome | None = None,
    failure: TaskFailure | None = None,
    cancelled: bool = False,
    now: datetime | None = None,
    rng: random.Random | None = None,
) -> str | None:
    """
    Records the attempt's outcome. Returns the new task status, or None if
    the claim is stale (lease lost / reclaimed): then nothing is written.
    """
    now = now or utcnow()
    rng = rng or random.Random()
    run = lock_run(db, claim.run_id, now)
    task = db.get(Task, claim.task_id, populate_existing=True)
    if task is None or not _holds(task, claim):
        db.rollback()
        logger.warning(
            "Discarding stale outcome for task %s (worker %s, token %s)",
            claim.task_id,
            claim.worker_id,
            claim.fencing_token,
        )
        return None
    attempt = db.get(TaskAttempt, claim.attempt_id)
    actor = f"worker:{claim.worker_id}"

    def close_attempt(status: str, code: str | None = None, message: str | None = None) -> None:
        if attempt is not None:
            attempt.status, attempt.finished_at, attempt.error_code, attempt.error_message = status, now, code, message

    if cancelled or task.status == S.CANCEL_REQUESTED or run.cancel_requested_at is not None:
        close_attempt("cancelled")
        if task.status != S.CANCEL_REQUESTED:
            S.transition_task(task, S.CANCEL_REQUESTED)
        _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="CANCELLED", actor=actor)
    elif outcome is not None:
        if len(json.dumps(outcome.result, default=str)) > MAX_RESULT_BYTES:
            close_attempt("failed", "RESULT_TOO_LARGE")
            _finish(db, run, task, S.FAILED, now, event="TASK_FAILED", code="RESULT_TOO_LARGE", actor=actor)
        else:
            task.result = outcome.result
            if task.status == S.CLAIMED:
                S.transition_task(task, S.RUNNING)
            if outcome.status == "skipped":
                close_attempt("skipped")
                _finish(
                    db,
                    run,
                    task,
                    S.SKIPPED,
                    now,
                    event="TASK_SKIPPED",
                    code="HANDLER_SKIPPED",
                    message=outcome.reason,
                    actor=actor,
                )
            else:
                close_attempt("succeeded")
                _finish(db, run, task, S.SUCCEEDED, now, event="TASK_SUCCEEDED", actor=actor)
    else:
        failure = failure or TaskFailure("HANDLER_ERROR", "the handler failed")
        message = str(failure)[:1000]
        close_attempt("failed", failure.code, message)
        if task.status == S.CLAIMED:
            S.transition_task(task, S.RUNNING)
        deadline = aware(task.deadline_at)
        if failure.retryable and task.attempt_count < task.max_attempts:
            delay = backoff_seconds(task, rng)
            if deadline is not None and now + timedelta(seconds=delay) >= deadline:
                _finish(
                    db,
                    run,
                    task,
                    S.FAILED,
                    now,
                    event="TASK_FAILED",
                    code="DEADLINE_EXCEEDED",
                    message=f"retry would exceed the deadline ({failure.code})",
                    actor=actor,
                )
            else:
                S.transition_task(task, S.RETRY_WAIT)
                task.error_code, task.error_message = failure.code, message
                task.next_attempt_at = now + timedelta(seconds=delay)
                task.lease_owner, task.lease_expires_at = None, None
                emit(
                    db,
                    run.id,
                    "TASK_RETRY_SCHEDULED",
                    actor=actor,
                    task_id=task.id,
                    payload={
                        "task": task.key,
                        "code": failure.code,
                        "attempt": task.attempt_count,
                        "retry_in_seconds": round(delay, 3),
                    },
                )
        else:
            # The code stays the real cause; exhaustion of a retryable failure is stated in the message.
            if failure.retryable:
                message = f"retries exhausted after {task.attempt_count} attempts: {message}"
            _finish(db, run, task, S.FAILED, now, event="TASK_FAILED", code=failure.code, message=message, actor=actor)
    advance(db, registry, run, now)
    db.commit()
    return task.status


# ── Gates, cancellation, resume ────────────────────────────────────────────


def resolve_gate(
    db: Session,
    registry: Registry,
    run_id: str,
    task_key: str,
    *,
    approved: bool,
    actor: str,
    now: datetime | None = None,
) -> Task:
    now = now or utcnow()
    run = lock_run(db, run_id, now)
    task = db.execute(select(Task).where(Task.run_id == run_id, Task.key == task_key)).scalar_one_or_none()
    if task is None or task.status != S.WAITING_APPROVAL:
        db.rollback()
        raise InvalidRunState(f"task {task_key} is not waiting for approval")
    if registry.get_handler(task.task_type, task.task_version).mode != "gate":
        db.rollback()  # a suspended worker task is released with release_suspended(), never "approved" as done
        raise InvalidRunState(f"task {task_key} is not a gate")
    _finish(
        db,
        run,
        task,
        S.SUCCEEDED if approved else S.FAILED,
        now,
        event="TASK_APPROVED" if approved else "TASK_REJECTED",
        code=None if approved else "REJECTED",
        actor=actor,
    )
    advance(db, registry, run, now)
    db.commit()
    return task


def suspend(db: Session, registry: Registry, claim: Claim, signal: TaskSuspended, now: datetime | None = None) -> bool:
    """
    Parks a running worker task in `waiting_approval` and releases its lease.
    Fenced like complete(); returns False (nothing written) for a stale claim.
    A cancel requested meanwhile wins: the task is cancelled instead.
    """
    now = now or utcnow()
    run = lock_run(db, claim.run_id, now)
    task = db.get(Task, claim.task_id, populate_existing=True)
    if task is None or not _holds(task, claim):
        db.rollback()
        return False
    attempt = db.get(TaskAttempt, claim.attempt_id)
    actor = f"worker:{claim.worker_id}"
    if task.status == S.CANCEL_REQUESTED or run.cancel_requested_at is not None:
        if attempt is not None:
            attempt.status, attempt.finished_at = "cancelled", now
        if task.status != S.CANCEL_REQUESTED:
            S.transition_task(task, S.CANCEL_REQUESTED)
        _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="CANCELLED", actor=actor)
    else:
        if task.status == S.CLAIMED:
            S.transition_task(task, S.RUNNING)
        S.transition_task(task, S.WAITING_APPROVAL)
        task.lease_owner, task.lease_expires_at = None, None
        if attempt is not None:
            attempt.status, attempt.finished_at = "suspended", now
        emit(
            db,
            run.id,
            "TASK_SUSPENDED",
            actor=actor,
            task_id=task.id,
            payload={"task": task.key, "reason": signal.reason},
        )
        if signal.still_waiting is not None and not signal.still_waiting(db):
            # The decision landed between the handler's last write and this lock: continue now.
            S.transition_task(task, S.READY)
            task.next_attempt_at = now
            task.deadline_at = now + timedelta(seconds=task.total_timeout_seconds)
            task.max_attempts = task.attempt_count + task.attempt_budget
            emit(db, run.id, "TASK_RESUMED", actor=actor, task_id=task.id, payload={"task": task.key})
    advance(db, registry, run, now)
    db.commit()
    return True


def release_suspended(
    db: Session, registry: Registry, run_id: str, task_id: str, *, actor: str, now: datetime | None = None
) -> Task:
    """
    Makes a suspended worker task claimable again (after the person it waited
    for decided). Waiting time does not count: the deadline restarts and the
    task gets a fresh attempt budget, since suspension is not a failure.
    """
    now = now or utcnow()
    run = lock_run(db, run_id, now)
    task = db.get(Task, task_id, populate_existing=True)
    if task is None or task.run_id != run_id or task.status != S.WAITING_APPROVAL:
        db.rollback()
        raise InvalidRunState("the task is not suspended")
    if registry.get_handler(task.task_type, task.task_version).mode != "worker":
        db.rollback()
        raise InvalidRunState("gate tasks are resolved with resolve_gate()")
    S.transition_task(task, S.READY)
    task.next_attempt_at = now
    task.deadline_at = now + timedelta(seconds=task.total_timeout_seconds)
    task.max_attempts = task.attempt_count + task.attempt_budget
    task.error_code = task.error_message = None
    emit(db, run.id, "TASK_RESUMED", actor=actor, task_id=task.id, payload={"task": task.key})
    advance(db, registry, run, now)
    db.commit()
    return task


def holds_lease(db: Session, run_id: str, task_id: str, fencing_token: int, now: datetime | None = None) -> bool:
    """
    For handlers that write their own durable state: locks the run (the same
    lock order as every engine mutation) and reports whether this attempt
    still owns the task. Call inside the transaction that performs the write
    and commit only if it returns True, so a stale worker never commits.
    """
    lock_run(db, run_id, now or utcnow())
    task = db.get(Task, task_id, populate_existing=True)
    return task is not None and task.fencing_token == fencing_token and task.status in S.IN_FLIGHT


def cancel_run(db: Session, registry: Registry, run_id: str, *, actor: str, now: datetime | None = None) -> WorkflowRun:
    """
    Durable cancellation: queued work is cancelled immediately; running tasks
    are flagged CANCEL_REQUESTED and stop cooperatively (their workers see it
    on the next heartbeat; provider calls are checked before every attempt).
    """
    now = now or utcnow()
    run = lock_run(db, run_id, now)
    if run.status in S.RUN_TERMINAL:
        db.rollback()
        raise InvalidRunState(f"run is already {run.status}")
    if run.cancel_requested_at is None:
        run.cancel_requested_at = now
        emit(db, run.id, "RUN_CANCEL_REQUESTED", actor=actor)
        for task in run.tasks:
            if task.status in (S.PENDING, S.READY, S.RETRY_WAIT, S.WAITING_APPROVAL):
                _finish(db, run, task, S.CANCELLED, now, event="TASK_CANCELLED", code="RUN_CANCELLED")
            elif task.status in (S.CLAIMED, S.RUNNING):
                S.transition_task(task, S.CANCEL_REQUESTED)
                task.cancel_requested_at = now
                emit(db, run.id, "TASK_CANCEL_REQUESTED", actor=actor, task_id=task.id, payload={"task": task.key})
        advance(db, registry, run, now)
    db.commit()
    db.refresh(run)
    return run


def resume_run(db: Session, registry: Registry, run_id: str, *, actor: str, now: datetime | None = None) -> WorkflowRun:
    """
    Resumes a failed or cancelled run: succeeded tasks are kept (never
    re-executed); failed, cancelled and upstream-skipped tasks return to
    pending with a fresh attempt budget.
    """
    now = now or utcnow()
    run = lock_run(db, run_id, now)
    if run.status not in (S.RUN_FAILED, S.RUN_CANCELLED):
        db.rollback()
        raise InvalidRunState(f"only failed or cancelled runs can be resumed (run is {run.status})")
    run.cancel_requested_at, run.completed_at, run.error_code, run.error_message = None, None, None, None
    reset = 0
    for task in run.tasks:
        resumable = task.status in (S.FAILED, S.CANCELLED) or (
            task.status == S.SKIPPED and (task.error_code or "").startswith("UPSTREAM")
        )
        if resumable:
            S.transition_task(task, S.PENDING)
            task.max_attempts = task.attempt_count + task.attempt_budget
            task.error_code = task.error_message = None
            task.deadline_at = task.next_attempt_at = task.cancel_requested_at = task.completed_at = None
            reset += 1
    run.status = S.RUN_RUNNING
    emit(db, run.id, "RUN_RESUMED", actor=actor, payload={"tasks_reset": reset})
    advance(db, registry, run, now)
    db.commit()
    db.refresh(run)
    return run


# ── Context for handlers ───────────────────────────────────────────────────


def build_context(db: Session, claim: Claim, clock: Callable[[], datetime]) -> TaskContext:
    task = db.get(Task, claim.task_id, populate_existing=True)
    run = db.get(WorkflowRun, claim.run_id, populate_existing=True)
    assert task is not None and run is not None
    dep_ids = [d for d, _ in _dependencies(db, [task.id])[task.id]]
    dep_tasks: list[Task] = list(db.execute(select(Task).where(Task.id.in_(dep_ids))).scalars()) if dep_ids else []
    ctx = TaskContext(
        db=db,
        run_id=run.id,
        task_id=task.id,
        task_key=task.key,
        project_id=run.project_id,
        organization_id=run.organization_id,
        created_by=run.created_by,
        attempt_number=claim.attempt_number,
        fencing_token=claim.fencing_token,
        input=dict(task.input or {}),
        run_input=dict(run.input or {}),
        dependency_results={t.key: t.result for t in dep_tasks},
        deadline_at=aware(task.deadline_at),
        spec_snapshot_version=run.spec_snapshot_version,
        clock=clock,
    )
    db.rollback()
    return ctx
