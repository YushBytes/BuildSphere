"""
The Phase 2 Queue implementation: the `boom_runs` table itself, claimed via
a compare-and-swap UPDATE (src/boom/repositories/runs.py:claim_next).

Why not Redis/RQ/Celery/Temporal: this project has no queue/broker
dependency today (see pyproject.toml), Postgres is already the durable
store every run's state lives in, and a database-backed claim gives
crash-safe, at-least-once execution with zero new infrastructure — which
is what Section 25 of the Phase 2 brief asks for ("prefer the simplest
solution... do not introduce a complex distributed architecture"). If
throughput or multi-process fan-out ever outgrows polling a table, swap
this class for a Redis/RQ-backed one behind the same `Queue` interface —
no caller changes.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from src.boom.models import BoomRun

from ..repositories import runs as runs_repo
from .base import Queue

DEFAULT_STALE_LOCK_SECONDS = 120


class DatabaseQueue(Queue):
    def __init__(self, *, stale_after_seconds: int = DEFAULT_STALE_LOCK_SECONDS):
        self.stale_after_seconds = stale_after_seconds

    def enqueue(self, db: Session, run_id: str) -> None:
        """
        A run is claimable as soon as it's created (PENDING, unlocked) —
        this only needs to exist for the explicit "make ready again" case
        (e.g. a manual re-queue), so it just clears any lock/backoff.
        """
        db.execute(
            update(BoomRun).where(BoomRun.id == run_id).values(locked_by=None, locked_at=None, next_wake_at=None)
        )
        db.commit()

    def claim_next(self, db: Session, *, worker_id: str) -> Optional[BoomRun]:
        return runs_repo.claim_next(
            db, worker_id=worker_id, stale_after_seconds=self.stale_after_seconds,
            now=datetime.now(timezone.utc),
        )
