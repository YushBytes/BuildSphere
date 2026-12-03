"""
The Boom worker entry point.

Deliberately NOT started inside FastAPI's startup — running a polling loop
in-process with the API server makes local dev/testing awkward and
couples API uptime to worker uptime for no reason (Section 11 of the
Phase 2 brief). Run it as its own process:

    python -m src.boom.workers.worker

Environment:
    BOOM_WORKER_POLL_INTERVAL_SECONDS  (default 2.0) — sleep between empty polls
    BOOM_WORKER_STALE_LOCK_SECONDS     (default 120)  — crashed-worker lock timeout
"""
import logging
import os
import time
import uuid
from typing import Optional

from src.platform.database import get_session_factory

from ..queue import DatabaseQueue, Queue
from ..queue.db_queue import DEFAULT_STALE_LOCK_SECONDS
from ..repositories import runs as runs_repo
from .executor import RunExecutor
from .lease import Lease

logger = logging.getLogger("buildsphere.boom.worker")


class Worker:
    def __init__(
        self, *, queue: Optional[Queue] = None, worker_id: Optional[str] = None,
        executor: Optional[RunExecutor] = None, session_factory=None,
    ):
        self.queue = queue or DatabaseQueue(
            stale_after_seconds=int(os.getenv("BOOM_WORKER_STALE_LOCK_SECONDS", "120"))
        )
        # Renew well inside the stale window so a live worker never looks dead.
        stale_after = getattr(self.queue, "stale_after_seconds", DEFAULT_STALE_LOCK_SECONDS)
        self.lease_renew_interval_seconds = max(stale_after / 3.0, 0.05)
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.executor = executor or RunExecutor()
        self._session_factory = session_factory or get_session_factory()

    def process_once(self) -> bool:
        """Claims and fully drives one run. Returns False if there was nothing claimable."""
        db = self._session_factory()
        try:
            run = self.queue.claim_next(db, worker_id=self.worker_id)
            if run is None:
                return False
            logger.info("Worker %s claimed run %s", self.worker_id, run.id)
            lease = Lease(
                run_id=run.id, worker_id=self.worker_id, session_factory=self._session_factory,
                renew_interval_seconds=self.lease_renew_interval_seconds,
            )
            try:
                self.executor.run_to_completion(db, run, lease=lease)
            finally:
                db.rollback()  # never let a failed transaction block the release below
                runs_repo.release_lock(db, run.id, worker_id=self.worker_id)
            return True
        finally:
            db.close()

    def run_forever(self, *, poll_interval: Optional[float] = None, max_iterations: Optional[int] = None) -> None:
        poll_interval = poll_interval if poll_interval is not None else float(
            os.getenv("BOOM_WORKER_POLL_INTERVAL_SECONDS", "2.0")
        )
        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            did_work = self.process_once()
            iterations += 1
            if not did_work:
                time.sleep(poll_interval)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    Worker().run_forever()


if __name__ == "__main__":
    main()
