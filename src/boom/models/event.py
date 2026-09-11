import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base


def _uuid_str() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BoomEvent(Base):
    """
    An immutable, append-only entry in a run's persisted history.

    Primary-keyed by an autoincrementing integer (`seq`), not the usual
    UUID mixin, because event ordering must be total and gap-free for the
    events-stream API's cursor (src/platform/api/runs.py) — timestamps
    alone can collide within the same run under fast/synchronous test
    execution. `id` is still a UUID for external references, kept unique.

    Never put secrets in `payload` — see src/boom/events/emitter.py, which
    is the only place BoomEvent rows should be constructed from.
    """

    __tablename__ = "boom_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(36), default=_uuid_str, unique=True, index=True, nullable=False)

    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_id: Mapped[str | None] = mapped_column(
        ForeignKey("boom_stages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

    run: Mapped["BoomRun"] = relationship("BoomRun", back_populates="events")

    def __repr__(self) -> str:
        return f"<BoomEvent seq={self.seq!r} run_id={self.run_id!r} type={self.event_type!r}>"
