"""
Boom run API: /v1/projects/{project_id}/runs/...

Read, cancel, resume and stream runs of registered workflows. Runs are
created by workflow-specific endpoints (src/workflows/api.py) that perform
their own preconditions; there is no endpoint that accepts arbitrary task
types. Every route requires the API key and project membership; a run that
belongs to another project is reported as not found.
"""

import json
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user

from . import service
from . import states as S
from .models import Task, TaskAttempt, TaskDependency, WorkflowRun
from .registry import Registry

router = APIRouter(prefix="/v1/projects/{project_id}/runs", tags=["boom-runs"], dependencies=[Depends(require_api_key)])

SSE_POLL_SECONDS = 0.2
SSE_MAX_SECONDS = 15.0


def get_registry(request: Request) -> Registry:
    registry = getattr(request.app.state, "boom_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="Workflow registry is not configured.")
    return registry


class TaskSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    key: str
    task_type: str
    task_version: int
    status: str
    attempt_count: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    next_attempt_at: datetime | None
    deadline_at: datetime | None
    lease_owner: str | None
    lease_expires_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None


class AttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_number: int
    fencing_token: int
    worker_id: str
    status: str
    error_code: str | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class TaskDetail(TaskSummary):
    input: dict[str, Any]
    result: dict[str, Any] | None
    depends_on: list[dict[str, str]]
    attempts: list[AttemptRead]


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    workflow_type: str
    workflow_version: int
    status: str
    input: dict[str, Any]
    spec_snapshot_version: int | None
    spec_snapshot_sha256: str | None
    idempotency_key: str | None
    error_code: str | None
    error_message: str | None
    created_by: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cancel_requested_at: datetime | None


class RunDetail(RunRead):
    tasks: list[TaskSummary]


class RunPage(BaseModel):
    items: list[RunRead]
    total: int
    limit: int
    offset: int


def _run(db: Session, project: Project, run_id: str) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None or run.project_id != project.id:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run


@router.get("", response_model=RunPage)
def list_runs(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
):
    stmt = select(WorkflowRun).where(WorkflowRun.project_id == project.id)
    if status:
        stmt = stmt.where(WorkflowRun.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    items = db.execute(stmt.order_by(WorkflowRun.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    return RunPage(items=[RunRead.model_validate(r) for r in items], total=total, limit=limit, offset=offset)


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    run = _run(db, project, run_id)
    return RunDetail.model_validate(
        {**RunRead.model_validate(run).model_dump(), "tasks": [TaskSummary.model_validate(t) for t in run.tasks]}
    )


@router.get("/{run_id}/tasks/{task_id}", response_model=TaskDetail)
def get_task(
    run_id: str, task_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    run = _run(db, project, run_id)
    task = db.get(Task, task_id)
    if task is None or task.run_id != run.id:
        raise HTTPException(status_code=404, detail="Task not found.")
    deps = db.execute(
        select(Task.key, TaskDependency.condition)
        .join(TaskDependency, TaskDependency.depends_on_id == Task.id)
        .where(TaskDependency.task_id == task.id)
    ).all()
    attempts = db.execute(
        select(TaskAttempt).where(TaskAttempt.task_id == task.id).order_by(TaskAttempt.attempt_number)
    ).scalars()
    return TaskDetail.model_validate(
        {
            **TaskSummary.model_validate(task).model_dump(),
            "input": task.input,
            "result": task.result,
            "depends_on": [{"task": k, "condition": c} for k, c in deps],
            "attempts": [AttemptRead.model_validate(a) for a in attempts],
        }
    )


@router.post("/{run_id}/cancel", response_model=RunRead)
def cancel_run(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    registry: Registry = Depends(get_registry),
):
    _run(db, project, run_id)
    try:
        return service.cancel_run(db, registry, run_id, actor=f"user:{user.id}")
    except service.InvalidRunState as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/{run_id}/resume", response_model=RunRead)
def resume_run(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    registry: Registry = Depends(get_registry),
):
    _run(db, project, run_id)
    try:
        return service.resume_run(db, registry, run_id, actor=f"user:{user.id}")
    except service.InvalidRunState as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


def _cursor(after: int, last_event_id: str | None) -> int:
    if last_event_id is not None and last_event_id.strip().isdigit():
        return max(after, int(last_event_id.strip()))
    return after


@router.get("/{run_id}/events")
def stream_events(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    after: int = Query(0, ge=0),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
):
    """
    Ordered, resumable SSE. Each message's `id` is the run's gapless event
    sequence; reconnect with Last-Event-ID (or ?after=) to continue. A
    connection streams for up to SSE_MAX_SECONDS, ending early with
    STREAM_END once the run is terminal and fully replayed.
    """
    run = _run(db, project, run_id)
    start_seq = _cursor(after, last_event_id)

    def stream():
        cursor, began = start_seq, time.monotonic()
        while True:
            batch = service.events_after(db, run.id, cursor)
            for event in batch:
                cursor = event.seq
                yield f"id: {event.seq}\nevent: {event.event_type}\ndata: {json.dumps(event.payload, default=str)}\n\n"
            db.rollback()
            current = db.get(WorkflowRun, run.id, populate_existing=True)
            if current is not None and current.status in S.RUN_TERMINAL and not batch:
                yield f"id: {cursor}\nevent: STREAM_END\ndata: {json.dumps({'status': current.status})}\n\n"
                return
            if time.monotonic() - began >= SSE_MAX_SECONDS:
                return
            time.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(stream(), media_type="text/event-stream")
