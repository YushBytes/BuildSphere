"""
A worker's lease on a claimed BoomRun.

`claim_next()` stamps `locked_by`/`locked_at`; a lock older than the stale
timeout is reclaimable by another worker (crash recovery). Without renewal,
any stage that runs longer than that timeout would be claimed and executed
a second time while the first worker is still running it. The lease fixes
both halves of that:

- `heartbeat()` renews `locked_at` from a background thread (its own DB
  session) while a stage executes, so a healthy long-running stage keeps its
  claim;
- `still_held()` is checked before any result is written, so a worker that
  did lose its claim (e.g. it was paused longer than the timeout) discards
  its result instead of overwriting the new owner's work.

This narrows, but does not completely eliminate, the window for duplicate
side effects: stages remain at-least-once and must tolerate re-execution.
"""
import logging
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable

from ..repositories import runs as runs_repo

logger = logging.getLogger("buildsphere.boom.lease")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Lease:
    def __init__(self, *, run_id: str, worker_id: str, session_factory: Callable, renew_interval_seconds: float):
        if renew_interval_seconds <= 0:
            raise ValueError("renew_interval_seconds must be positive")
        self.run_id = run_id
        self.worker_id = worker_id
        self._session_factory = session_factory
        self._interval = renew_interval_seconds
        self._lost = threading.Event()

    @property
    def lost(self) -> bool:
        return self._lost.is_set()

    def renew(self, db) -> bool:
        if self.lost:
            return False
        if not runs_repo.renew_lease(db, self.run_id, worker_id=self.worker_id, now=_utcnow()):
            self._lost.set()
            logger.warning("Worker %s lost its lease on run %s", self.worker_id, self.run_id)
            return False
        return True

    def still_held(self, db) -> bool:
        """True if the lease was never lost and can be renewed right now."""
        return self.renew(db)

    @contextmanager
    def heartbeat(self):
        stop = threading.Event()

        def _beat():
            while not stop.wait(self._interval):
                session = self._session_factory()
                try:
                    if not self.renew(session):
                        return
                except Exception:  # noqa: BLE001 — a failed beat must not kill the worker; next beat retries
                    logger.exception("Lease heartbeat failed for run %s", self.run_id)
                finally:
                    session.close()

        thread = threading.Thread(target=_beat, name=f"boom-lease-{self.run_id[:8]}", daemon=True)
        thread.start()
        try:
            yield self
        finally:
            stop.set()
            thread.join(timeout=self._interval + 5)
