"""
Legacy Boom runs (read-only history).

Runs of the retired four-stage LaunchPad pipeline (intent -> figma ->
generate -> validate) stay readable, including their persisted event log.
They can no longer be created or cancelled: new work runs on the Phase 3
task engine (/v1/projects/{project_id}/runs).
"""

import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from src.boom.models import BoomRun
from src.boom.repositories import events as events_repo
from src.boom.repositories import runs as runs_repo
from src.boom.schemas.run import RunRead
from src.platform.models import Project

from .deps import get_authorized_project, get_db, get_run_with_access
from .retired import gone

router = APIRouter(tags=["platform-legacy-runs"])

NEW_RUNS = "POST /v1/projects/{project_id}/runs"


@router.get("/platform/projects/{project_id}/runs", response_model=list[RunRead])
def list_legacy_runs(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return runs_repo.list_for_project(db, project.id)


@router.get("/platform/projects/{project_id}/runs/{run_id}", response_model=RunRead)
def get_legacy_run(run: BoomRun = Depends(get_run_with_access)):
    return run


@router.get("/platform/projects/{project_id}/runs/{run_id}/events")
def legacy_run_events(
    db: Session = Depends(get_db),
    run: BoomRun = Depends(get_run_with_access),
    after: int = Query(0, ge=0),
):
    """The complete persisted history of a legacy run, as SSE (legacy runs can no longer change)."""
    events = events_repo.list_for_run(db, run.id, after_seq=after)
    body = "".join(f"id: {e.seq}\nevent: {e.event_type}\ndata: {json.dumps(e.payload)}\n\n" for e in events)
    last = events[-1].seq if events else after
    body += f"id: {last}\nevent: STREAM_END\ndata: {json.dumps({'status': run.status.value})}\n\n"
    return StreamingResponse(iter([body]), media_type="text/event-stream")


@router.post("/platform/projects/{project_id}/runs", include_in_schema=False)
def create_legacy_run_retired():
    return gone("The legacy four-stage pipeline", NEW_RUNS)


@router.post("/platform/projects/{project_id}/runs/{run_id}/cancel", include_in_schema=False)
def cancel_legacy_run_retired():
    return gone("Cancelling legacy runs", "POST /v1/projects/{project_id}/runs/{run_id}/cancel")
