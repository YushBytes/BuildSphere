"""Read-only project assistance. Context is resolved inside the authorized project."""

import asyncio
import json
import time
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import get_registry
from src.boom.engine.models import WorkflowRun
from src.config import get_settings
from src.intelligence.models import CopilotTurn
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.database import get_session_factory
from src.platform.models import OrganizationMembership, Project, User, UserStatus
from src.platform.services.auth import get_current_user
from src.project_intel.models import GraphNode, ProjectAnalysis
from src.project_intel.source import SourceUnavailable, excerpt
from src.quality.models import QualityRun
from src.quality.secrets import redact

from .copilot import WORKFLOW

router = APIRouter(prefix="/v1/projects/{project_id}/copilot", dependencies=[Depends(require_api_key)])
SSE_MAX_SECONDS = 15.0
SSE_POLL_SECONDS = 0.5


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    question: str = Field(min_length=1, max_length=2400)
    page: str = Field(default="overview", pattern=r"^[a-z-]{1,40}$")
    analysis_id: UUID | None = None
    node_id: str | None = Field(default=None, max_length=40)
    use_history: bool = True
    use_project_memory: bool = False


class Turn(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    question: str
    answer: str | None
    status: str
    provider: str
    context: dict
    created_at: datetime
    failure_code: str | None = None

    @field_validator("created_at")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)


def _history(project: Project, user: User):
    return (
        select(CopilotTurn)
        .where(CopilotTurn.project_id == project.id, CopilotTurn.user_id == user.id)
        .order_by(CopilotTurn.created_at.desc(), CopilotTurn.id.desc())
    )


@router.get("/turns", response_model=list[Turn])
def history(
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    turns = list(reversed(db.scalars(_history(project, user).limit(30)).all()))
    keys = [f"copilot:{turn.id}" for turn in turns if turn.status == "failed"]
    failures = (
        {
            run.idempotency_key: run.error_code
            for run in db.scalars(
                select(WorkflowRun).where(WorkflowRun.project_id == project.id, WorkflowRun.idempotency_key.in_(keys))
            )
        }
        if keys
        else {}
    )
    return [
        Turn.model_validate(turn).model_copy(update={"failure_code": failures.get(f"copilot:{turn.id}")})
        for turn in turns
    ]


@router.delete("/turns", status_code=204)
def clear_history(
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if db.scalar(_history(project, user).where(CopilotTurn.status == "pending").limit(1)) is not None:
        raise HTTPException(409, "Cancel or finish pending responses before clearing this conversation.")
    db.execute(
        delete(CopilotTurn).where(
            CopilotTurn.project_id == project.id, CopilotTurn.user_id == user.id, CopilotTurn.status != "pending"
        )
    )
    db.commit()
    return Response(status_code=204)


@router.get("/turns/{turn_id}/events")
def stream_turn(
    turn_id: UUID,
    request: Request,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if db.scalar(_history(project, user).where(CopilotTurn.id == str(turn_id))) is None:
        raise HTTPException(404, "Conversation request not found.")
    project_id, user_id = project.id, user.id
    sessions = get_session_factory()

    db.rollback()

    def read_snapshot():
        with sessions() as session:
            turn = session.scalar(
                select(CopilotTurn)
                .join(Project, Project.id == CopilotTurn.project_id)
                .join(
                    OrganizationMembership,
                    (OrganizationMembership.organization_id == Project.organization_id)
                    & (OrganizationMembership.user_id == user_id),
                )
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    CopilotTurn.id == str(turn_id),
                    CopilotTurn.user_id == user_id,
                    CopilotTurn.project_id == project_id,
                    User.status == UserStatus.ACTIVE,
                )
            )
            return {"id": turn.id, "answer": turn.answer, "status": turn.status} if turn else None

    async def events():
        began = time.monotonic()
        previous = None
        sequence = 0
        while time.monotonic() - began < SSE_MAX_SECONDS:
            if await request.is_disconnected():
                return
            # A single fresh query enforces personal ownership, active identity and current org membership.
            snapshot = await asyncio.to_thread(read_snapshot)
            if snapshot is None:
                yield 'event: STREAM_END\ndata: {"status":"unavailable"}\n\n'
                return
            if snapshot != previous:
                sequence += 1
                yield f"id: {sequence}\nevent: TURN\ndata: {json.dumps(snapshot)}\n\n"
                previous = snapshot
            if snapshot["status"] != "pending":
                yield f"event: STREAM_END\ndata: {json.dumps({'status': snapshot['status']})}\n\n"
                return
            await asyncio.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/turns/{turn_id}/cancel", response_model=Turn)
def cancel(
    turn_id: UUID,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    turn = db.scalar(_history(project, user).where(CopilotTurn.id == str(turn_id)))
    if turn is None:
        raise HTTPException(404, "Conversation request not found.")
    db.execute(
        update(CopilotTurn)
        .where(CopilotTurn.id == turn.id, CopilotTurn.status == "pending")
        .values(status="cancelled", answer=None)
    )
    db.commit()
    db.refresh(turn)
    job = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.project_id == project.id,
            WorkflowRun.idempotency_key == f"copilot:{turn.id}",
        )
    )
    if job is not None and turn.status == "cancelled" and job.status not in {"completed", "failed", "cancelled"}:
        engine.cancel_run(db, registry, job.id, actor=f"user:{user.id}")
    return turn


@router.post("/turns", response_model=Turn, status_code=202)
def ask(
    payload: Question,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    if payload.page in {"understand", "learn"} and payload.analysis_id is None:
        raise HTTPException(422, "Select an explicit source analysis before asking about this project version.")
    context = {
        "project": redact(project.name),
        "status": project.status.value,
        "page": payload.page,
        "history_mode": "recent" if payload.use_history else "off",
        "project_memory_mode": "on" if payload.use_project_memory else "off",
    }
    request_context_keys = ("page", "node_id", "history_mode", "project_memory_mode") + (
        ("analysis_id",) if payload.analysis_id else ()
    )
    source = None
    if payload.analysis_id:
        analysis = db.get(ProjectAnalysis, str(payload.analysis_id))
        if analysis is None or analysis.project_id != project.id or analysis.status != "ready":
            raise HTTPException(404, "Completed analysis not found in this project.")
        context["analysis_id"] = analysis.id
        context["snapshot_id"] = analysis.snapshot_id
        if payload.node_id:
            node = db.get(GraphNode, (analysis.id, payload.node_id))
            if node is None:
                raise HTTPException(404, "Component not found in this analysis.")
            context.update(node_id=node.node_id, name=redact(node.name), kind=node.kind, path=redact(node.path or ""))
            if node.path:
                try:
                    source = excerpt(db, project, analysis.snapshot_id, node.path, node.line_start or 1)
                    source["lines"] = [line[:500] for line in source["lines"][:80]]
                    context["source_sha256"] = source["sha256"]
                    context["source_start_line"] = str(source["start_line"])
                except SourceUnavailable:
                    context["source_status"] = "unavailable"
    elif payload.node_id:
        raise HTTPException(422, "Select a completed analysis for this component.")
    question = redact(payload.question)
    if question != payload.question:
        raise HTTPException(422, "Remove potential credentials before sending your question.")
    latest_run = db.scalar(
        select(WorkflowRun)
        .where(
            WorkflowRun.project_id == project.id,
            WorkflowRun.workflow_type != WORKFLOW,
        )
        .order_by(WorkflowRun.created_at.desc())
        .limit(1)
    )
    if latest_run:
        context.update(workflow_id=latest_run.id, workflow_status=latest_run.status)
    latest_check = db.scalar(
        select(QualityRun).where(QualityRun.project_id == project.id).order_by(QualityRun.created_at.desc()).limit(1)
    )
    if latest_check:
        context.update(quality_id=latest_check.id, quality_gate=latest_check.gate_outcome or "pending")
    saved = db.get(CopilotTurn, str(payload.request_id))
    if saved is not None:
        if (
            saved.project_id != project.id
            or saved.user_id != user.id
            or saved.question != question
            or any(
                saved.context.get(
                    key, "recent" if key == "history_mode" else "off" if key == "project_memory_mode" else None
                )
                != context.get(key)
                for key in request_context_keys
            )
        ):
            raise HTTPException(409, "Request identifier is unavailable.")
        return saved
    if (
        db.scalar(
            select(WorkflowRun.id).where(
                WorkflowRun.project_id == project.id, WorkflowRun.idempotency_key == f"copilot:{payload.request_id}"
            )
        )
        is not None
    ):
        raise HTTPException(409, "This request identifier was already used. Submit a new request.")
    settings = get_settings()
    if settings.llm_provider != "gemini" or not settings.gemini_api_key:
        raise HTTPException(503, "Configure a live AI provider to ask Copilot.")
    turn = CopilotTurn(
        id=str(payload.request_id),
        project_id=project.id,
        user_id=user.id,
        question=question,
        status="pending",
        provider=settings.llm_provider,
        context=context,
    )
    db.add(turn)
    try:
        job, _created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=WORKFLOW,
            run_input={"turn_id": turn.id},
            actor_id=user.id,
            idempotency_key=f"copilot:{turn.id}",
        )
    except IntegrityError:
        db.rollback()
        saved = db.scalar(_history(project, user).where(CopilotTurn.id == str(payload.request_id)))
        if (
            saved is None
            or saved.question != question
            or any(
                saved.context.get(
                    key, "recent" if key == "history_mode" else "off" if key == "project_memory_mode" else None
                )
                != context.get(key)
                for key in request_context_keys
            )
        ):
            raise HTTPException(409, "Request identifier is unavailable.") from None
        return saved
    saved = db.get(CopilotTurn, str(payload.request_id))
    if saved is not None:
        saved.context = {**saved.context, "run_id": job.id}
        db.commit()
        db.refresh(saved)
    return saved
