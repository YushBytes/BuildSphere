"""
Worker heartbeats (Phase 12): each Boom worker records that it is alive every housekeeping interval, so readiness
checks and the readiness view can tell whether any worker is processing tasks (an API without workers accepts work
that never runs).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import DateTime, String, func, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from src.platform.database.base import Base


class WorkerHeartbeat(Base):
    __tablename__ = "platform_worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def record_worker_heartbeat(db: Session, worker_id: str) -> None:
    now = datetime.now(UTC)
    if not db.execute(
        update(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id).values(last_seen_at=now)
    ).rowcount:
        db.add(WorkerHeartbeat(worker_id=worker_id[:64], last_seen_at=now, started_at=now))
    db.commit()


def live_workers(db: Session, *, within_seconds: int = 120) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=within_seconds)
    return int(
        db.execute(
            select(func.count()).select_from(WorkerHeartbeat).where(WorkerHeartbeat.last_seen_at >= cutoff)
        ).scalar_one()
    )
