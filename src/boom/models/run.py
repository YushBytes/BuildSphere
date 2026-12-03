from datetime import datetime
from typing import List, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from src.platform.models.enums import enum_values
from src.platform.models.job import Job
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin
from src.platform.models.project import Project
from .enums import BoomRunStatus


class BoomRun(UUIDPKMixin, TimestampMixin, Base):
    """
    A durable Boom orchestration run: one execution of
    intent -> figma -> generate -> validate(stub) for a project.

    Every run is backed 1:1 by a Phase 1 `Job` row (`job_id`) so the
    platform's existing job lifecycle/audit surface keeps working — the
    Job mirrors the run's coarse-grained status while `BoomStage` /
    `BoomEvent` carry the fine-grained, per-stage detail Job was never
    meant to hold. See src/boom/services/job_sync.py.

    `locked_by` / `locked_at` implement the database-backed queue's claim
    (a compare-and-swap UPDATE, see src/boom/repositories/runs.py) —
    this table IS the queue; there is no separate queue table. A stale
    lock (worker crashed mid-stage) is reclaimable after a timeout, which
    is how crash recovery works — see docs/architecture/boom-engine.md "Crash recovery".
    """

    __tablename__ = "boom_runs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_boom_run_project_idempotency_key"),
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(
        ForeignKey("platform_jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[BoomRunStatus] = mapped_column(
        Enum(BoomRunStatus, name="boom_run_status", values_callable=enum_values), default=BoomRunStatus.PENDING, nullable=False, index=True
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    plan: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    plan_version: Mapped[str] = mapped_column(String(20), default="1", nullable=False)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)

    cancellation_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Queue claim bookkeeping — see docstring above.
    locked_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    locked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    next_wake_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # viewonly: Boom owns this relationship one-directionally so Phase 1's
    # Project/Job models never need to know Boom exists.
    project: Mapped["Project"] = relationship("Project", viewonly=True)
    job: Mapped["Job"] = relationship("Job", viewonly=True)

    stages: Mapped[List["BoomStage"]] = relationship(
        "BoomStage", back_populates="run", cascade="all, delete-orphan", order_by="BoomStage.sequence"
    )
    events: Mapped[List["BoomEvent"]] = relationship(
        "BoomEvent", back_populates="run", cascade="all, delete-orphan", order_by="BoomEvent.seq"
    )

    def __repr__(self) -> str:
        return f"<BoomRun id={self.id!r} status={self.status!r}>"
