from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from .enums import JobStatus, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class Job(UUIDPKMixin, TimestampMixin, Base):
    """
    Foundation record for the future asynchronous Boom orchestration engine.

    Phase 1 only persists job records — no worker, queue, or orchestration
    exists yet. `type` is a free-form string (not an enum) since the set of
    job kinds will expand significantly once the Boom engine and
    provisioning phases land; only `status` is a closed, enumerable set.
    """

    __tablename__ = "platform_jobs"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status", values_callable=enum_values), default=JobStatus.QUEUED, nullable=False, index=True
    )
    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)

    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="jobs")

    def __repr__(self) -> str:
        return f"<Job id={self.id!r} type={self.type!r} status={self.status!r}>"
