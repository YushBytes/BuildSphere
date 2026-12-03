"""
The Boom executor: drives one claimed run through its stages until it
either finishes (DONE/FAILED/CANCELLED) or must wait (a stage's retry
backoff hasn't elapsed yet) — at which point control returns to the
worker loop so another run can be processed.

Durability / crash-recovery model (see docs/architecture/boom-engine.md for the full writeup):
every state change that matters is committed to the database *before* the
next external call is made — a stage is marked RUNNING with attempt_count
already incremented, and committed, before `stage.execute()` runs. If the
process dies mid-execute(), the row is left RUNNING with the attempt
already counted. Recovery does not special-case this: `_select_next_stage`
treats RUNNING the same as PENDING (it's simply "not yet finished"), so
the next worker to claim the run re-executes it — emitting a
STAGE_RECOVERED event first — respecting the same `max_attempts` bound.
This is at-least-once execution, not exactly-once: a stage's side effects
(e.g. GenerateStage writing files) must tolerate being repeated. Boom does
not claim stronger guarantees than that.
"""
import logging
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Optional

from sqlalchemy.orm import Session

from src.platform.models.job import Job
from src.platform.models.project import Project

from ..events import EventType, emit
from ..exceptions import PlanValidationError, StageExecutionError
from ..models import BoomRun, BoomStage
from ..models.enums import BoomRunStatus, StageName, StageStatus
from ..repositories import stages as stages_repo
from ..services import planner
from ..services.job_sync import sync_job_from_run
from ..services.retry import compute_backoff
from ..stages.base import StageContext, StageOutcome
from ..stages.registry import STAGE_RUN_STATE, get_stage
from ..state_machine import TERMINAL_STATUSES, apply_transition
from .lease import Lease

logger = logging.getLogger("buildsphere.boom.executor")

ClockFn = Callable[[], datetime]


class _LeaseLost(Exception):
    """Internal: this worker no longer owns the run; stop without writing."""


class RunExecutor:
    def __init__(self, *, clock: Optional[ClockFn] = None):
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def run_to_completion(self, db: Session, run: BoomRun, *, lease: Optional[Lease] = None) -> BoomRun:
        """
        Drives the run until it is terminal or must wait for a retry backoff.

        `lease` (supplied by the worker) fences every write: the lease is
        renewed before each step and kept alive by a heartbeat while a stage
        executes; if it was lost, the executor stops and discards the
        in-flight stage result. Direct callers (tests) may omit it.
        """
        try:
            return self._drive(db, run, lease)
        except _LeaseLost:
            db.rollback()
            logger.warning("Abandoning run %s: lease lost; another worker owns it now", run.id)
            return run

    def _drive(self, db: Session, run: BoomRun, lease: Optional[Lease]) -> BoomRun:
        while True:
            db.refresh(run)

            if run.status in TERMINAL_STATUSES:
                return run

            if lease is not None and not lease.still_held(db):
                raise _LeaseLost()

            if run.status == BoomRunStatus.PENDING:
                emit(db, run=run, event_type=EventType.RUN_STARTED, payload={})
                db.commit()

            if run.cancellation_requested_at is not None:
                self._cancel(db, run)
                return run

            stages = stages_repo.list_for_run(db, run.id)
            stages_by_name: Dict[StageName, BoomStage] = {StageName(s.name): s for s in stages}
            next_stage = self._select_next_stage(stages)

            if next_stage is None:
                self._complete_run(db, run, stages_by_name)
                return run

            now = self._clock()
            if next_stage.next_retry_at is not None and next_stage.next_retry_at > now:
                run.next_wake_at = next_stage.next_retry_at
                db.commit()
                return run

            recovered = next_stage.status == StageStatus.RUNNING
            self._execute_stage(db, run, next_stage, stages_by_name, recovered=recovered, lease=lease)
            # Loop again: re-check cancellation / pick the next stage / complete.

    @staticmethod
    def _select_next_stage(stages) -> Optional[BoomStage]:
        for stage in stages:
            if stage.status in (StageStatus.SUCCEEDED, StageStatus.SKIPPED, StageStatus.CANCELLED):
                continue
            return stage
        return None

    def _execute_stage(
        self, db: Session, run: BoomRun, stage: BoomStage,
        stages_by_name: Dict[StageName, BoomStage], *, recovered: bool, lease: Optional[Lease] = None,
    ) -> None:
        stage_impl = get_stage(StageName(stage.name))
        target_state = STAGE_RUN_STATE[StageName(stage.name)]
        now = self._clock()

        if run.status != target_state:
            apply_transition(run, target_state, now=now)
            job = db.get(Job, run.job_id)
            sync_job_from_run(job, run, now)
            db.commit()
            emit(db, run=run, stage=stage, event_type=EventType.STAGE_QUEUED, payload={"stage": stage.name.value})

        if recovered:
            emit(db, run=run, stage=stage, event_type=EventType.STAGE_RECOVERED,
                 payload={"attempt_count": stage.attempt_count})
            if stage.attempt_count >= stage.max_attempts:
                # Every allowed attempt already started and none finished —
                # the worker died mid-stage each time. Executing again could
                # crash the next worker the same way, forever, so fail the
                # stage without running it.
                self._handle_stage_failure(db, run, stage, StageExecutionError(
                    f"Stage {stage.name.value!r} was interrupted on all {stage.max_attempts} attempt(s) "
                    "(worker crash or lost lease); not retrying.",
                    retryable=False,
                ))
                return

        stage.input = stage_impl.build_input(run, stages_by_name)
        stage.status = StageStatus.RUNNING
        stage.attempt_count += 1
        stage.started_at = stage.started_at or now
        db.commit()
        emit(db, run=run, stage=stage, event_type=EventType.STAGE_STARTED,
             payload={"stage": stage.name.value, "attempt": stage.attempt_count})

        ctx = StageContext(db=db, run=run, stage=stage, project=db.get(Project, run.project_id))
        failure: Optional[StageExecutionError] = None
        with (lease.heartbeat() if lease is not None else nullcontext()):
            try:
                result = stage_impl.execute(ctx)
            except StageExecutionError as e:
                failure = e
            except Exception as e:  # noqa: BLE001 — normalize any unexpected error, never leak it raw
                logger.exception("Unhandled exception in Boom stage %s for run %s", stage.name, run.id)
                failure = StageExecutionError(str(e), retryable=False)

        # Fence: if another worker took the run over while this stage ran,
        # its outcome (success or failure) must not be written.
        if lease is not None and not lease.still_held(db):
            raise _LeaseLost()

        if failure is not None:
            self._handle_stage_failure(db, run, stage, failure)
            return

        completed = self._clock()
        stage.completed_at = completed
        stage.next_retry_at = None
        stage.error = None

        if result.outcome == StageOutcome.SKIPPED:
            stage.status = StageStatus.SKIPPED
            stage.output = result.output
            db.commit()
            emit(db, run=run, stage=stage, event_type=EventType.STAGE_SKIPPED,
                 payload={"reason": result.output.get("reason")})
        else:
            stage.status = StageStatus.SUCCEEDED
            stage.output = result.output
            db.commit()
            emit(db, run=run, stage=stage, event_type=EventType.STAGE_SUCCEEDED, payload={})

        if StageName(stage.name) == StageName.INTENT and stage.status == StageStatus.SUCCEEDED:
            self._validate_plan(db, run, stage)

    def _validate_plan(self, db: Session, run: BoomRun, intent_stage: BoomStage) -> None:
        manifest = (intent_stage.output or {}).get("manifest", {})
        try:
            resolution = planner.resolve_plugins(db, manifest=manifest)
        except PlanValidationError as e:
            now = self._clock()
            run.error = str(e)[:2000]
            apply_transition(run, BoomRunStatus.FAILED, now=now)
            job = db.get(Job, run.job_id)
            sync_job_from_run(job, run, now)
            db.commit()
            emit(db, run=run, event_type=EventType.RUN_FAILED,
                 payload={"reason": "plan_validation_failed", "error": str(e)[:500]})
            return

        plan = dict(run.plan or {})
        plan["plugins"] = resolution["plugins"]
        plan["plugins_resolved_at"] = resolution["resolved_at"]
        run.plan = plan
        db.commit()
        emit(db, run=run, event_type=EventType.PLAN_CREATED,
             payload={"plugins": resolution["plugins"], "phase": "post_intent_resolution"})

    def _handle_stage_failure(self, db: Session, run: BoomRun, stage: BoomStage, exc: StageExecutionError) -> None:
        now = self._clock()
        stage.error = str(exc)[:2000]

        if exc.retryable and stage.attempt_count < stage.max_attempts:
            delay = compute_backoff(stage.attempt_count)
            stage.status = StageStatus.PENDING
            stage.next_retry_at = now + timedelta(seconds=delay)
            db.commit()
            emit(db, run=run, stage=stage, event_type=EventType.STAGE_RETRYING,
                 payload={"attempt": stage.attempt_count, "max_attempts": stage.max_attempts, "retry_in_seconds": delay})
            run.next_wake_at = stage.next_retry_at
            db.commit()
            return

        stage.status = StageStatus.FAILED
        stage.completed_at = now
        db.commit()
        emit(db, run=run, stage=stage, event_type=EventType.STAGE_FAILED,
             payload={"attempt": stage.attempt_count, "max_attempts": stage.max_attempts})

        run.error = stage.error
        apply_transition(run, BoomRunStatus.FAILED, now=now)
        job = db.get(Job, run.job_id)
        sync_job_from_run(job, run, now)
        db.commit()
        emit(db, run=run, event_type=EventType.RUN_FAILED, payload={"failed_stage": stage.name.value})

    def _complete_run(self, db: Session, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> None:
        now = self._clock()
        result = {}
        for name, stage in stages_by_name.items():
            if stage.status == StageStatus.SKIPPED:
                result[name.value] = {"skipped": True, **(stage.output or {})}
            else:
                result[name.value] = stage.output or {}
        run.result = result
        apply_transition(run, BoomRunStatus.DONE, now=now)
        job = db.get(Job, run.job_id)
        sync_job_from_run(job, run, now)
        db.commit()
        emit(db, run=run, event_type=EventType.RUN_SUCCEEDED, payload={})

    def _cancel(self, db: Session, run: BoomRun) -> None:
        now = self._clock()
        stages = stages_repo.list_for_run(db, run.id)
        for stage in stages:
            if stage.status == StageStatus.PENDING:
                stage.status = StageStatus.CANCELLED
                stage.completed_at = now
        apply_transition(run, BoomRunStatus.CANCELLED, now=now)
        job = db.get(Job, run.job_id)
        sync_job_from_run(job, run, now)
        db.commit()
        emit(db, run=run, event_type=EventType.RUN_CANCELLED, payload={})
