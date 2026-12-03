"""
Asynchronous Intelligence and planning APIs (Phase 3).

- POST /v1/projects/{id}/intelligence/brief-runs           202: start engineering_brief@1
- GET  /v1/projects/{id}/intelligence/brief-runs/{run_id}  run, tasks, snapshot and approval state
- POST /v1/projects/{id}/intelligence/brief-runs/{run_id}/approval
       owner/admin: approve or reject the exact snapshot the run produced (hash echoed);
       records the decision through Intelligence, then resolves the run's gate
- POST /v1/projects/{id}/planning-runs                      202: start engineering_plan@1 from an
       approved snapshot (validated now, and again by the task when it runs)

Run creation accepts an `Idempotency-Key` header; replaying it with the same
input returns the original run (200), with different input 409.
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine import states as S
from src.boom.engine.api import RunDetail, RunRead, TaskSummary, get_registry
from src.boom.engine.models import Task, WorkflowRun
from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence import repository as intelligence_repo
from src.intelligence.errors import PreconditionFailed
from src.intelligence.service import IntelligenceService
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError

from .definitions import BRIEF, PLAN
from .intelligence import snapshot_result

router = APIRouter(prefix="/v1/projects/{project_id}", dependencies=[Depends(require_api_key)], tags=["workflows"])

IdempotencyKey = Header(default=None, alias="Idempotency-Key", max_length=255)


class BriefRunRead(RunDetail):
    snapshot: dict[str, Any] | None = None
    approval: Literal["not_ready", "waiting", "approved", "rejected", "pending"] = "pending"


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(default=None, max_length=2000)


class PlanningRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_version: int = Field(ge=1)


def _conflict(code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=409, content={"code": code, "detail": detail})


def _created(response: Response, created: bool) -> None:
    response.status_code = 202 if created else 200


def _brief_run(db: Session, project: Project, run_id: str) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None or run.project_id != project.id or run.workflow_type != BRIEF:
        raise NotFoundError(f"Brief run {run_id} not found.")
    return run


def _brief_view(db: Session, run: WorkflowRun) -> dict[str, Any]:
    tasks = list(db.query(Task).filter(Task.run_id == run.id).order_by(Task.created_at, Task.key))
    gate = next((t for t in tasks if t.key == "approval"), None)
    state = "pending"
    if gate is not None:
        state = {S.WAITING_APPROVAL: "waiting", S.SUCCEEDED: "approved", S.FAILED: "rejected"}.get(gate.status, state)
        if gate.status == S.SKIPPED:
            state = "not_ready"
    view = RunRead.model_validate(run).model_dump()
    view.update(tasks=[TaskSummary.model_validate(t) for t in tasks], snapshot=snapshot_result(db, run), approval=state)
    return view


@router.post("/intelligence/brief-runs", response_model=BriefRunRead, status_code=202)
def start_brief_run(
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = IdempotencyKey,
):
    if intelligence_repo.latest_idea(db, project.id) is None:
        raise PreconditionFailed("Submit an idea first.")
    try:
        run, created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=BRIEF,
            run_input={},
            actor_id=user.id,
            idempotency_key=idempotency_key,
        )
    except engine.RunConflict as exc:
        return _conflict("idempotency_conflict", str(exc))
    _created(response, created)
    return _brief_view(db, run)


@router.get("/intelligence/brief-runs/{run_id}", response_model=BriefRunRead)
def get_brief_run(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _brief_view(db, _brief_run(db, project, run_id))


@router.post("/intelligence/brief-runs/{run_id}/approval", response_model=BriefRunRead)
def decide_brief_run(
    run_id: str,
    payload: ApprovalRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    run = _brief_run(db, project, run_id)
    gate = db.query(Task).filter(Task.run_id == run.id, Task.key == "approval").one()
    snap = snapshot_result(db, run)
    if gate.status != S.WAITING_APPROVAL or snap is None:
        return _conflict("not_waiting_for_approval", "This run is not waiting for approval.")
    # Intelligence verifies integrity, the echoed hash, readiness and currency, and records the decision.
    IntelligenceService(db).decide_specification(
        project,
        snap["version"],
        decision=payload.decision,
        content_sha256=payload.content_sha256,
        note=payload.note,
        actor=user,
    )
    try:
        engine.resolve_gate(
            db, registry, run.id, "approval", approved=payload.decision == "approved", actor=f"user:{user.id}"
        )
    except engine.InvalidRunState:
        db.rollback()  # resolved concurrently; the recorded decision stands
    db.expire_all()
    return _brief_view(db, _brief_run(db, project, run.id))


@router.post("/planning-runs", response_model=RunRead, status_code=202)
def start_planning_run(
    payload: PlanningRunRequest,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = IdempotencyKey,
):
    try:
        accepted = accept_snapshot(
            IntelligenceService(db).snapshot_source(project),
            project_id=project.id,
            organization_id=project.organization_id,
            version=payload.snapshot_version,
        )
    except SpecificationRejected as exc:
        return _conflict(exc.code.lower(), str(exc))
    snap = accepted.snapshot
    try:
        run, created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=PLAN,
            run_input={"snapshot_version": snap.version},
            actor_id=user.id,
            idempotency_key=idempotency_key,
            snapshot=(snap.snapshot_id, snap.version, snap.content_sha256),
        )
    except engine.RunConflict as exc:
        return _conflict("idempotency_conflict", str(exc))
    _created(response, created)
    return run
