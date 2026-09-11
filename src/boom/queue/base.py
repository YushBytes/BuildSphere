"""
The abstraction between Boom and whatever durably queues run execution.

Boom code (services, API, worker) depends only on this Protocol, never on
a specific implementation — see DatabaseQueue for why Phase 2 uses the
platform Postgres database itself as the queue instead of adding a new
piece of infrastructure (Redis/RQ/Celery/Temporal). Swapping in a
different backend later means writing one new class here, not touching
callers.
"""
from abc import ABC, abstractmethod
from typing import Optional

from sqlalchemy.orm import Session

from src.boom.models import BoomRun


class Queue(ABC):
    @abstractmethod
    def enqueue(self, db: Session, run_id: str) -> None:
        """Make `run_id` claimable by a worker. Idempotent."""

    @abstractmethod
    def claim_next(self, db: Session, *, worker_id: str) -> Optional[BoomRun]:
        """Atomically claim and return the next claimable run, or None."""
