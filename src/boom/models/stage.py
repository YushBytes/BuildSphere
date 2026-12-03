from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from src.platform.models.enums import enum_values
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin
from .enums import StageName, StageStatus


class BoomStage(UUIDPKMixin, TimestampMixin, Base):
    """
    One durable, independently retryable execution step within a BoomRun.

    `name` is a closed enum (see StageName) resolved against an allowlisted
    stage registry (src/boom/stages/registry.py) — never used for dynamic
    dispatch — so a persisted/user-influenced value can never invoke
    arbitrary Python.
    """

    __tablename__ = "boom_stages"
    __table_args__ = (
        UniqueConstraint("run_id", "name", name="uq_boom_stage_run_name"),
    )

    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[StageName] = mapped_column(Enum(StageName, name="boom_stage_name", values_callable=enum_values), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[StageStatus] = mapped_column(
        Enum(StageStatus, name="boom_stage_status", values_callable=enum_values), default=StageStatus.PENDING, nullable=False, index=True
    )

    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    output: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["BoomRun"] = relationship("BoomRun", back_populates="stages")

    def __repr__(self) -> str:
        return f"<BoomStage run_id={self.run_id!r} name={self.name!r} status={self.status!r}>"
