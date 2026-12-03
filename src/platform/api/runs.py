"""
Boom run endpoints — the Platform API surface for the orchestration engine.

Run creation only ever creates a PENDING row (see src/boom/services/
runs_service.py); stage execution happens out-of-band in the Boom worker
(src/boom/workers/worker.py). This module never drives the state machine.
"""
import json
import time
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from src.boom.exceptions import RunNotCancellableError
from src.boom.models import BoomRun
from src.boom.repositories import events as events_repo
from src.boom.schemas.run import RunCreate, RunRead
from src.boom.services import runs_service
from src.boom.state_machine import TERMINAL_STATUSES
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user
from src.platform.services.errors import ConflictError
from .deps import get_authorized_project, get_db, get_run_with_access

router = APIRouter(tags=["platform-boom-runs"])

# The events endpoint streams via bounded polling of the persisted event
# log (the source of truth) rather than a live pub/sub push — see
# docs/architecture/boom-engine.md "Event stream". Kept short so a client that never
# reconnects can't hold a worker-thread/connection open indefinitely; a
# client resumes with `?after=<last seq seen>`.
SSE_POLL_INTERVAL_SECONDS = 0.1
SSE_MAX_POLL_ITERATIONS = 20


@router.post("/platform/projects/{project_id}/runs", response_model=RunRead)
def create_run(
    payload: RunCreate, response: Response, db: Session = Depends(get_db),
    project: Project = Depends(get_authorized_project), current_user: User = Depends(get_current_user),
):
    run, created = runs_service.create_run(
        db, project=project, description=payload.description, figma_tags=payload.figma_tags,
        idempotency_key=payload.idempotency_key, actor=current_user,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return run


@router.get("/platform/projects/{project_id}/runs", response_model=List[RunRead])
def list_runs(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return runs_service.list_runs(db, project)


@router.get("/platform/projects/{project_id}/runs/{run_id}", response_model=RunRead)
def get_run(run: BoomRun = Depends(get_run_with_access)):
    return run


@router.post("/platform/projects/{project_id}/runs/{run_id}/cancel", response_model=RunRead)
def cancel_run(
    db: Session = Depends(get_db), project: Project = Depends(get_authorized_project),
    run: BoomRun = Depends(get_run_with_access), current_user: User = Depends(get_current_user),
):
    try:
        return runs_service.request_cancellation(db, run=run, project=project, actor=current_user)
    except RunNotCancellableError as e:
        raise ConflictError(str(e))


def _sse_line(event_id: str, seq: int, event_type: str, payload: dict) -> str:
    return f"id: {seq}\nevent: {event_type}\ndata: {json.dumps(payload)}\n\n"


def _resume_cursor(after: int, last_event_id: Optional[str]) -> int:
    """The higher of `?after=` and a numeric `Last-Event-ID` (sent by EventSource on reconnect)."""
    cursor = after
    if last_event_id is not None and last_event_id.strip().isdigit():
        cursor = max(cursor, int(last_event_id.strip()))
    return cursor


@router.get("/platform/projects/{project_id}/runs/{run_id}/events")
def stream_run_events(
    db: Session = Depends(get_db), run: BoomRun = Depends(get_run_with_access),
    after: int = Query(0, ge=0, description="Only stream events with seq greater than this."),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
):
    run_id = run.id
    start_seq = _resume_cursor(after, last_event_id)

    def _event_stream():
        last_seq = start_seq
        iterations = 0
        while True:
            pending = events_repo.list_for_run(db, run_id, after_seq=last_seq)
            for event in pending:
                last_seq = event.seq
                yield _sse_line(event.id, event.seq, event.event_type, event.payload)

            db.expire_all()
            current = db.get(BoomRun, run_id)
            is_terminal = current is not None and current.status in TERMINAL_STATUSES

            if is_terminal and not pending:
                yield _sse_line("done", last_seq, "STREAM_END", {"status": current.status.value})
                return

            iterations += 1
            if iterations >= SSE_MAX_POLL_ITERATIONS:
                return
            time.sleep(SSE_POLL_INTERVAL_SECONDS)

    return StreamingResponse(_event_stream(), media_type="text/event-stream")
