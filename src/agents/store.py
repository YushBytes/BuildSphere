"""
Durable, fenced persistence of agent executions (Phase 4).

Every write runs in its own short transaction that first takes the Boom run
lock and verifies this attempt still owns the task (`holds_lease`). A worker
that lost its lease therefore can never commit actions, approvals, events or
results: it gets LeaseLost and stops. Events go to the run's ordered Boom
event stream in the same transaction as the state they describe.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.boom.engine import service as boom

from .context import AgentContext
from .models import AgentAction, AgentApproval, AgentExecution
from .sanitize import sanitize

T = TypeVar("T")


class LeaseLost(Exception):  # noqa: N818 — control-flow signal
    """This attempt no longer owns the Boom task; nothing was written."""


@dataclass(frozen=True)
class Snapshot:
    execution: AgentExecution
    actions: list[AgentAction]
    approvals: dict[str, AgentApproval]  # by action id


def utcnow() -> datetime:
    return datetime.now(UTC)


class ExecutionStore:
    def __init__(self, session_factory: Callable[[], Session], clock: Callable[[], datetime] = utcnow):
        self.session_factory = session_factory
        self.clock = clock

    # ── reads ───────────────────────────────────────────────────────────────

    def load(self, execution_id: str) -> Snapshot:
        db = self.session_factory()
        try:
            execution = db.get(AgentExecution, execution_id)
            if execution is None:
                raise LookupError(execution_id)
            actions = list(
                db.execute(
                    select(AgentAction).where(AgentAction.execution_id == execution_id).order_by(AgentAction.seq)
                ).scalars()
            )
            approvals = {
                a.action_id: a
                for a in db.execute(select(AgentApproval).where(AgentApproval.execution_id == execution_id)).scalars()
            }
            db.expunge_all()
            return Snapshot(execution, actions, approvals)
        finally:
            db.close()

    def cancel_requested(self, ctx: AgentContext) -> bool:
        """Durable cancellation check (does not wait for the next heartbeat)."""
        from src.boom.engine import states
        from src.boom.engine.models import Task, WorkflowRun

        db = self.session_factory()
        try:
            task_status = db.execute(select(Task.status).where(Task.id == ctx.task_id)).scalar_one_or_none()
            requested = db.execute(
                select(WorkflowRun.cancel_requested_at).where(WorkflowRun.id == ctx.run_id)
            ).scalar_one_or_none()
            return requested is not None or task_status in (states.CANCEL_REQUESTED, states.CANCELLED)
        finally:
            db.close()

    # ── fenced writes ───────────────────────────────────────────────────────

    def _fenced(self, ctx: AgentContext, fn: Callable[[Session, datetime], T]) -> T:
        db = self.session_factory()
        now = self.clock()
        try:
            if not boom.holds_lease(db, ctx.run_id, ctx.task_id, ctx.fencing_token, now):
                db.rollback()
                raise LeaseLost()
            result = fn(db, now)
            db.commit()
            return result
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _event(self, db: Session, ctx: AgentContext, event_type: str, payload: dict[str, Any]) -> None:
        boom.emit(
            db,
            ctx.run_id,
            event_type,
            actor=f"agent:{ctx.agent_id}@{ctx.agent_version}",
            task_id=ctx.task_id,
            payload=sanitize(payload, max_bytes=3500),
        )

    def start(self, ctx: AgentContext) -> None:
        def write(db: Session, now: datetime) -> None:
            db.execute(
                update(AgentExecution)
                .where(AgentExecution.id == ctx.execution_id)
                .values(status="running", updated_at=now)
            )
            row = db.get(AgentExecution, ctx.execution_id)
            if row is not None and row.started_at is None:
                row.started_at = now
            self._event(db, ctx, "AGENT_STARTED", {"attempt": ctx.attempt_number})

        self._fenced(ctx, write)

    def append_action(
        self,
        ctx: AgentContext,
        *,
        seq: int,
        step: int,
        kind: str,
        status: str,
        tool_ref: str | None = None,
        tool_input: dict | None = None,
        input_sha256: str | None = None,
        observation: dict | None = None,
        error_code: str | None = None,
        duration_ms: int | None = None,
        event: tuple[str, dict] | None = None,
    ) -> str:
        def write(db: Session, now: datetime) -> str:
            action = AgentAction(
                execution_id=ctx.execution_id,
                seq=seq,
                step=step,
                kind=kind,
                tool_ref=tool_ref,
                input=sanitize(tool_input) if tool_input is not None else None,
                input_sha256=input_sha256,
                observation=sanitize(observation) if observation is not None else None,
                status=status,
                error_code=error_code,
                attempt_number=ctx.attempt_number,
                duration_ms=duration_ms,
                created_at=now,
                updated_at=now,
            )
            db.add(action)
            db.execute(
                update(AgentExecution)
                .where(AgentExecution.id == ctx.execution_id)
                .values(steps_used=step, updated_at=now)
            )
            db.flush()
            if event:
                self._event(db, ctx, event[0], event[1])
            return action.id

        return self._fenced(ctx, write)

    def update_action(
        self,
        ctx: AgentContext,
        action_id: str,
        *,
        status: str,
        observation: dict | None = None,
        error_code: str | None = None,
        duration_ms: int | None = None,
        event: tuple[str, dict] | None = None,
    ) -> None:
        def write(db: Session, now: datetime) -> None:
            values: dict[str, Any] = {"status": status, "error_code": error_code, "updated_at": now}
            if observation is not None:
                values["observation"] = sanitize(observation)
            if duration_ms is not None:
                values["duration_ms"] = duration_ms
            db.execute(update(AgentAction).where(AgentAction.id == action_id).values(**values))
            if event:
                self._event(db, ctx, event[0], event[1])

        self._fenced(ctx, write)

    def request_approval(
        self, ctx: AgentContext, *, action_id: str, tool_ref: str, operation_sha256: str, ttl_seconds: int
    ) -> str:
        def write(db: Session, now: datetime) -> str:
            approval = AgentApproval(
                execution_id=ctx.execution_id,
                action_id=action_id,
                organization_id=ctx.organization_id,
                project_id=ctx.project_id,
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                tool_ref=tool_ref,
                operation_sha256=operation_sha256,
                status="pending",
                requested_at=now,
                expires_at=now + timedelta(seconds=ttl_seconds),
            )
            db.add(approval)
            db.execute(
                update(AgentAction)
                .where(AgentAction.id == action_id)
                .values(status="awaiting_approval", updated_at=now)
            )
            db.execute(
                update(AgentExecution)
                .where(AgentExecution.id == ctx.execution_id)
                .values(status="awaiting_approval", updated_at=now)
            )
            db.flush()
            self._event(
                db,
                ctx,
                "AGENT_APPROVAL_REQUESTED",
                {
                    "approval_id": approval.id,
                    "tool": tool_ref,
                    "operation_sha256": operation_sha256,
                    "expires_at": approval.expires_at.isoformat(),
                },
            )
            return approval.id

        return self._fenced(ctx, write)

    def expire_approval(self, ctx: AgentContext, approval_id: str) -> None:
        def write(db: Session, now: datetime) -> None:
            db.execute(
                update(AgentApproval)
                .where(AgentApproval.id == approval_id, AgentApproval.status == "pending")
                .values(status="expired", decided_at=now)
            )

        self._fenced(ctx, write)

    def finish(
        self,
        ctx: AgentContext,
        *,
        status: str,
        output: dict | None,
        reason: str,
        error_code: str | None = None,
        error_message: str | None = None,
        result_artifact_id: str | None = None,
        extra: dict | None = None,
        register_result: Callable[[Session], str] | None = None,
    ) -> str | None:
        """Records the terminal agent outcome; `register_result` stores the result artifact in the same fenced
        transaction, so a stale worker can never leave a result behind."""

        def write(db: Session, now: datetime) -> str | None:
            row = db.get(AgentExecution, ctx.execution_id)
            assert row is not None
            artifact_id = register_result(db) if register_result is not None else result_artifact_id
            row.status, row.output, row.completion_reason = status, output, reason
            row.error_code, row.error_message = error_code, (error_message or None) and error_message[:300]
            row.result_artifact_id, row.completed_at = artifact_id, now
            started = (
                row.started_at.replace(tzinfo=UTC)
                if row.started_at and row.started_at.tzinfo is None
                else row.started_at
            )
            duration_ms = int((now - started).total_seconds() * 1000) if started else None
            self._event(
                db,
                ctx,
                "AGENT_COMPLETED" if status == "succeeded" else "AGENT_FAILED",
                {
                    "reason": reason,
                    "code": error_code,
                    "steps": row.steps_used,
                    "duration_ms": duration_ms,
                    **(extra or {}),
                },
            )
            return artifact_id

        return self._fenced(ctx, write)


def approval_still_pending(approval_id: str) -> Callable[[Session], bool]:
    """For TaskSuspended.still_waiting: evaluated by Boom under the run lock."""

    def check(db: Session) -> bool:
        row = db.execute(select(AgentApproval.status).where(AgentApproval.id == approval_id)).scalar_one_or_none()
        return row == "pending"

    return check
