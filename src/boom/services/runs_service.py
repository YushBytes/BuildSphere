"""
Run creation, listing, and cancellation-request handling.

Stage execution itself lives in src/boom/workers/executor.py — this module
only ever creates PENDING rows and marks cancellation *requested*; it never
runs a stage or drives the state machine past PENDING.
"""
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.platform.models.project import Project
from src.platform.models.user import User
from src.platform.repositories import jobs as jobs_repo
from src.platform.services import audit

from ..events import EventType, emit
from ..exceptions import RunNotCancellableError
from ..models import BoomRun, BoomStage
from ..models.enums import BoomRunStatus
from ..repositories import runs as runs_repo
from ..stages.registry import DEFAULT_MAX_ATTEMPTS, STAGE_SEQUENCE
from ..state_machine import TERMINAL_STATUSES
from . import planner

JOB_TYPE_BOOM_RUN = "boom_run"


def create_run(
    db: Session, *, project: Project, description: str,
    figma_tags: Optional[List[str]] = None, idempotency_key: Optional[str] = None, actor: User,
) -> Tuple[BoomRun, bool]:
    """Returns (run, created). created=False means an existing run with the same idempotency key was reused."""
    description = (description or "").strip()
    if not description:
        raise ValueError("description is required")

    if idempotency_key:
        existing = runs_repo.get_by_idempotency_key(db, project_id=project.id, idempotency_key=idempotency_key)
        if existing is not None:
            return existing, False

    run_input = {
        "description": description,
        "figma_tags": sorted({t.strip() for t in (figma_tags or []) if t and t.strip()}),
    }
    plan = planner.build_initial_plan(run_input)

    job = jobs_repo.create(db, project_id=project.id, type_=JOB_TYPE_BOOM_RUN, input_=run_input)

    run = BoomRun(
        project_id=project.id, job_id=job.id, status=BoomRunStatus.PENDING,
        idempotency_key=idempotency_key, input=run_input, plan=plan, plan_version=planner.PLAN_VERSION,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = runs_repo.get_by_idempotency_key(db, project_id=project.id, idempotency_key=idempotency_key)
            if existing is not None:
                return existing, False
        raise

    for sequence, name in enumerate(STAGE_SEQUENCE):
        db.add(BoomStage(
            run_id=run.id, name=name, sequence=sequence,
            max_attempts=DEFAULT_MAX_ATTEMPTS[name], input={},
        ))
    db.flush()

    emit(db, run=run, event_type=EventType.RUN_CREATED,
         payload={"project_id": project.id, "idempotency_key": idempotency_key})
    emit(db, run=run, event_type=EventType.PLAN_CREATED,
         payload={"plan_version": planner.PLAN_VERSION, "stage_count": len(STAGE_SEQUENCE)})

    audit.record(
        db, action="boom_run.created", resource_type="boom_run", resource_id=run.id,
        organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        metadata={"job_id": job.id},
    )

    db.commit()
    db.refresh(run)
    return run, True


def get_run(db: Session, run_id: str) -> Optional[BoomRun]:
    return runs_repo.get_by_id(db, run_id)


def list_runs(db: Session, project: Project) -> List[BoomRun]:
    return runs_repo.list_for_project(db, project.id)


def request_cancellation(db: Session, *, run: BoomRun, project: Project, actor: User) -> BoomRun:
    if run.status in TERMINAL_STATUSES:
        raise RunNotCancellableError(f"Run {run.id} is already {run.status.value!r} and cannot be cancelled.")

    if run.cancellation_requested_at is None:
        run.cancellation_requested_at = datetime.now(timezone.utc)
        # A run waiting out a retry backoff isn't claimable until next_wake_at;
        # clear it so a worker picks the run up now and applies the cancellation
        # (the executor checks cancellation before selecting or running a stage).
        run.next_wake_at = None
        emit(db, run=run, event_type=EventType.RUN_CANCEL_REQUESTED, payload={})
        audit.record(
            db, action="boom_run.cancel_requested", resource_type="boom_run", resource_id=run.id,
            organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        )
        db.commit()
        db.refresh(run)
    return run
