"""Test helpers: drive Boom workers deterministically (controllable clock, no real waiting)."""

import threading
from datetime import UTC, datetime, timedelta

from src.boom.engine import states
from src.boom.engine.models import WorkflowRun
from src.boom.engine.worker import TaskWorker
from src.platform.database import get_session_factory


class Clock:
    def __init__(self):
        self.now = datetime.now(UTC)
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            return self.now

    def advance(self, seconds: float):
        with self._lock:
            self.now += timedelta(seconds=seconds)


def run_until_settled(registry, run_id: str, *, clock: Clock | None = None, max_cycles: int = 200) -> str:
    """
    Executes tasks until the run is terminal or waiting for approval. When
    nothing is claimable (e.g. a retry is backing off) the clock jumps ahead
    instead of sleeping. Returns the run status.
    """
    clock = clock or Clock()
    worker = TaskWorker(registry, get_session_factory(), worker_id="test-worker", lease_seconds=300, clock=clock)
    for _ in range(max_cycles):
        session = get_session_factory()()
        try:
            status = session.get(WorkflowRun, run_id).status
        finally:
            session.close()
        if status in states.RUN_TERMINAL or status == states.RUN_WAITING_APPROVAL:
            return status
        if not worker.run_once():
            clock.advance(90)
    raise AssertionError("run did not settle")
