"""
Persistence for the Boom task engine (Phase 3, ADR-007).

Statuses are strings validated by the state machines in states.py (not DB
enums). Every state change takes a write lock on its run row first
(service.lock_run), which serializes changes within a run, gives one lock
order (no deadlocks) and makes the per-run event sequence gapless.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


def _utcnow() -> datetime:
    return datetime.now(UTC)


class WorkflowRun(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "boom_workflow_runs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_boom_workflow_run_idempotency"),
        Index("ix_boom_workflow_runs_project_created", "project_id", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    workflow_type: Mapped[str] = mapped_column(String(80), nullable=False)
    workflow_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # Immutable specification snapshot this run was created from (planning runs).
    spec_snapshot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    spec_snapshot_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spec_snapshot_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    request_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tasks: Mapped[list["Task"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="Task.created_at"
    )


class Task(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "boom_tasks"
    __table_args__ = (
        UniqueConstraint("run_id", "key", name="uq_boom_task_run_key"),
        Index("ix_boom_tasks_claimable", "status", "next_attempt_at"),
        Index("ix_boom_tasks_lease", "status", "lease_expires_at"),
    )

    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    task_type: Mapped[str] = mapped_column(String(80), nullable=False)
    task_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    # Attempts granted per execution round (resume grants a fresh round).
    attempt_budget: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    total_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    retry_base_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    retry_cap_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=60.0)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fencing_token: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["WorkflowRun"] = relationship(back_populates="tasks")
    attempts: Mapped[list["TaskAttempt"]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="TaskAttempt.attempt_number"
    )


class TaskDependency(Base):
    __tablename__ = "boom_task_dependencies"
    __table_args__ = (PrimaryKeyConstraint("task_id", "depends_on_id", name="pk_boom_task_dependencies"),)

    task_id: Mapped[str] = mapped_column(ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False)
    depends_on_id: Mapped[str] = mapped_column(ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False)
    # "succeeded": the dependency must succeed; "completed": succeeded or skipped.
    condition: Mapped[str] = mapped_column(String(20), nullable=False, default="succeeded")


class TaskAttempt(UUIDPKMixin, Base):
    __tablename__ = "boom_task_attempts"
    __table_args__ = (UniqueConstraint("task_id", "attempt_number", name="uq_boom_task_attempt_number"),)

    task_id: Mapped[str] = mapped_column(ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(120), nullable=False)
    # claimed | running | succeeded | failed | cancelled | skipped | lost
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    task: Mapped["Task"] = relationship(back_populates="attempts")


class WorkflowEvent(UUIDPKMixin, Base):
    __tablename__ = "boom_workflow_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_boom_workflow_event_seq"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
