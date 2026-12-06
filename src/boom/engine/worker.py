"""
Generic Boom task worker.

Loop: claim one task -> start a heartbeat thread -> run the handler outside
any transaction -> record the outcome through the fenced `complete()`.

The heartbeat (its own DB session) renews the lease every lease/3 seconds,
observes cancellation, and enforces the per-attempt timeout. Handlers stop
cooperatively: they call `ctx.raise_if_cancelled()` between steps, and the
metered LLM client checks the same flags before every provider attempt. An
operation already in flight (e.g. one provider request) cannot be
interrupted; its result is discarded and no further work starts.

Run one or more worker processes; each executes one task at a time.
The entry point that registers BuildSphere's handlers is
`python -m src.workflows.worker` (composition root).
"""

import logging
import random
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime

from . import service
from .registry import Registry, TaskCancelled, TaskFailure, TaskOutcome, TaskSuspended

logger = logging.getLogger("buildsphere.boom.worker")


class TaskWorker:
    def __init__(
        self,
        registry: Registry,
        session_factory: Callable,
        *,
        worker_id: str | None = None,
        lease_seconds: int = 60,
        clock: Callable[[], datetime] = service.utcnow,
        rng: random.Random | None = None,
    ):
        if lease_seconds < 3:
            raise ValueError("lease_seconds must be at least 3")
        self.registry = registry
        self.session_factory = session_factory
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:10]}"
        self.lease_seconds = lease_seconds
        self.clock = clock
        self.rng = rng or random.Random()

    def run_once(self) -> bool:
        """Claims and executes at most one task. Returns False if nothing was claimable."""
        db = self.session_factory()
        try:
            claim = service.claim_next(
                db, self.registry, worker_id=self.worker_id, lease_seconds=self.lease_seconds, now=self.clock()
            )
            if claim is None:
                return False
            self._execute(db, claim)
            return True
        finally:
            db.close()

    def _execute(self, db, claim: service.Claim) -> None:
        from src.platform.observability import log_context

        with log_context(run_id=claim.run_id, task_id=claim.task_id):
            self._execute_in_context(db, claim)

    def _execute_in_context(self, db, claim: service.Claim) -> None:
        if not service.start(db, claim, now=self.clock()):
            return
        ctx = service.build_context(db, claim, self.clock)
        from .models import Task

        task = db.get(Task, claim.task_id)
        attempt_timeout = task.attempt_timeout_seconds if task is not None else self.lease_seconds
        db.rollback()
        handler = self.registry.get_handler(*self._handler_key(db, claim))
        started = time.monotonic()
        stop = threading.Event()

        def heartbeat() -> None:
            interval = max(self.lease_seconds / 3.0, 0.5)
            while not stop.wait(interval):
                hb = self.session_factory()
                try:
                    held, cancel = service.renew_lease(hb, claim, lease_seconds=self.lease_seconds, now=self.clock())
                    if not held:
                        ctx.lease_lost.set()
                    if cancel:
                        ctx.cancelled.set()
                except Exception:  # noqa: BLE001 — a failed beat must not kill the worker; the next one retries
                    logger.exception("Heartbeat failed for task %s", claim.task_id)
                finally:
                    hb.close()
                if time.monotonic() - started > attempt_timeout:
                    ctx.timed_out.set()
                if ctx.lease_lost.is_set():
                    return

        beat = threading.Thread(target=heartbeat, name=f"boom-heartbeat-{claim.task_id[:8]}", daemon=True)
        beat.start()
        outcome: TaskOutcome | None = None
        failure: TaskFailure | None = None
        cancelled = False
        suspended: TaskSuspended | None = None
        try:
            outcome = handler.run(ctx)
        except TaskSuspended as signal:
            suspended = signal
        except TaskCancelled:
            if ctx.timed_out.is_set() and not ctx.cancelled.is_set():
                failure = TaskFailure("ATTEMPT_TIMEOUT", "the attempt exceeded its timeout", retryable=True)
            else:
                cancelled = True
        except TaskFailure as exc:
            failure = exc
        except Exception as exc:  # noqa: BLE001 — never leak raw exceptions into task records
            logger.exception("Unhandled error in task %s (%s)", claim.task_id, handler.task_type)
            failure = TaskFailure("HANDLER_ERROR", f"unexpected {type(exc).__name__}", retryable=False)
        finally:
            stop.set()
            beat.join(timeout=5)
        db.rollback()
        if ctx.lease_lost.is_set():
            logger.warning("Lease lost for task %s; outcome discarded", claim.task_id)
            return
        if suspended is not None and not ctx.cancelled.is_set():
            service.suspend(db, self.registry, claim, suspended, now=self.clock())
            return
        if ctx.cancelled.is_set():
            cancelled = True
        service.complete(
            db,
            self.registry,
            claim,
            outcome=outcome,
            failure=failure,
            cancelled=cancelled,
            now=self.clock(),
            rng=self.rng,
        )

    @staticmethod
    def _handler_key(db, claim: service.Claim) -> tuple[str, int]:
        from .models import Task

        task = db.get(Task, claim.task_id)
        assert task is not None
        key = (task.task_type, task.task_version)
        db.rollback()
        return key

    def housekeeping(self) -> None:
        """
        Periodic, idempotent maintenance (Phase 12): a liveness heartbeat for readiness checks, settling abandoned
        usage reservations (ADR-008) and purging expired login states. Failures are logged, never fatal.
        """
        from src.config import get_settings
        from src.platform.auth.service import purge_expired
        from src.platform.health import record_worker_heartbeat
        from src.platform.usage.service import reconcile_stale_reservations

        db = self.session_factory()
        try:
            record_worker_heartbeat(db, self.worker_id)
            reconcile_stale_reservations(db, older_than_seconds=get_settings().usage_reservation_stale_seconds)
            purge_expired(db)
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("Worker housekeeping failed")
        finally:
            db.close()

    def run_forever(
        self, *, poll_interval: float = 1.0, stop: threading.Event | None = None, housekeeping_interval: float = 30.0
    ) -> None:
        stop = stop or threading.Event()
        last_housekeeping = 0.0
        while not stop.is_set():
            if time.monotonic() - last_housekeeping >= housekeeping_interval:
                self.housekeeping()
                last_housekeeping = time.monotonic()
            try:
                worked = self.run_once()
            except Exception:  # noqa: BLE001 — keep the worker alive; the task's lease will expire and be recovered
                logger.exception("Worker iteration failed")
                worked = False
            if not worked:
                stop.wait(poll_interval)
