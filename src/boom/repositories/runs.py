from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from src.boom.models import BoomRun
from src.boom.state_machine import TERMINAL_STATUSES


def create(db: Session, **kwargs) -> BoomRun:
    run = BoomRun(**kwargs)
    db.add(run)
    db.flush()
    return run


def get_by_id(db: Session, run_id: str) -> Optional[BoomRun]:
    return db.get(BoomRun, run_id)


def get_by_idempotency_key(db: Session, *, project_id: str, idempotency_key: str) -> Optional[BoomRun]:
    return db.execute(
        select(BoomRun).where(BoomRun.project_id == project_id, BoomRun.idempotency_key == idempotency_key)
    ).scalar_one_or_none()


def list_for_project(db: Session, project_id: str) -> List[BoomRun]:
    return list(
        db.execute(
            select(BoomRun).where(BoomRun.project_id == project_id).order_by(BoomRun.created_at.desc())
        ).scalars()
    )


def claim_next(
    db: Session, *, worker_id: str, stale_after_seconds: int, now: datetime
) -> Optional[BoomRun]:
    """
    Claims the oldest claimable run via a compare-and-swap UPDATE.

    A run is claimable if it isn't terminal, isn't locked (or its lock is
    older than `stale_after_seconds` — a crashed worker's lease expires),
    and isn't waiting on a stage's retry backoff. The UPDATE's WHERE
    clause re-checks the lock condition, so two workers racing for the
    same run only ever have one succeed (rowcount == 1) — this IS the
    queue's durability guarantee; see src/boom/models/run.py.
    """
    stale_before = now - timedelta(seconds=stale_after_seconds)
    candidate_ids = db.execute(
        select(BoomRun.id)
        .where(
            BoomRun.status.notin_(list(TERMINAL_STATUSES)),
            or_(BoomRun.locked_by.is_(None), BoomRun.locked_at < stale_before),
            or_(BoomRun.next_wake_at.is_(None), BoomRun.next_wake_at <= now),
        )
        .order_by(BoomRun.created_at)
    ).scalars().all()

    for run_id in candidate_ids:
        result = db.execute(
            update(BoomRun)
            .where(
                BoomRun.id == run_id,
                or_(BoomRun.locked_by.is_(None), BoomRun.locked_at < stale_before),
            )
            .values(locked_by=worker_id, locked_at=now)
        )
        db.commit()
        if result.rowcount == 1:
            return db.get(BoomRun, run_id)
    return None


def renew_lease(db: Session, run_id: str, *, worker_id: str, now: datetime) -> bool:
    """
    Extends `worker_id`'s claim on the run. Returns False if the worker no
    longer holds it (its lease went stale and another worker reclaimed the
    run) — the caller must then stop writing to the run.
    """
    result = db.execute(
        update(BoomRun)
        .where(BoomRun.id == run_id, BoomRun.locked_by == worker_id)
        .values(locked_at=now)
    )
    db.commit()
    return result.rowcount == 1


def release_lock(db: Session, run_id: str, *, worker_id: Optional[str] = None) -> None:
    """
    Releases the claim. With `worker_id`, only that worker's own claim is
    released — a worker whose lease was taken over must not clear the new
    owner's lock.
    """
    stmt = update(BoomRun).where(BoomRun.id == run_id)
    if worker_id is not None:
        stmt = stmt.where(BoomRun.locked_by == worker_id)
    db.execute(stmt.values(locked_by=None, locked_at=None))
    db.commit()
