"""Human-recorded, project-scoped memory. Entries confer no approval or execution authority."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.intelligence.models import ProjectDecision
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services import audit
from src.platform.services.auth import get_current_user
from src.project_intel.models import ProjectAnalysis
from src.quality.secrets import redact

router = APIRouter(prefix="/v1/projects/{project_id}/decisions", dependencies=[Depends(require_api_key)])


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    title: str = Field(min_length=1, max_length=120)
    decision: str = Field(min_length=1, max_length=1600)
    rationale: str = Field(min_length=1, max_length=1600)
    analysis_id: UUID | None = None
    supersedes_id: UUID | None = None

    @field_validator("title", "decision", "rationale")
    @classmethod
    def reject_credentials(cls, value: str) -> str:
        if redact(value) != value:
            raise ValueError("Remove potential credentials before recording a shared decision.")
        return value


class Decision(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    decision: str
    rationale: str
    created_by: str | None
    analysis_id: str | None
    supersedes_id: str | None
    superseded_by: str | None = None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)


class DecisionPage(BaseModel):
    items: list[Decision]
    total: int
    limit: int
    offset: int


@router.get("", response_model=DecisionPage)
def history(
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10000),
):
    response.headers["Cache-Control"] = "private, no-store"
    query = select(ProjectDecision).where(ProjectDecision.project_id == project.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        db.scalars(
            query.order_by(ProjectDecision.created_at.desc(), ProjectDecision.id.desc()).offset(offset).limit(limit)
        ).all()
    )
    successors: dict[str, str] = {}
    if rows:
        for parent_id, child_id in db.execute(
            select(ProjectDecision.supersedes_id, ProjectDecision.id).where(
                ProjectDecision.project_id == project.id,
                ProjectDecision.supersedes_id.in_([row.id for row in rows]),
            )
        ):
            if parent_id is not None:
                successors[parent_id] = child_id
    return DecisionPage(
        items=[
            Decision.model_validate(row).model_copy(update={"superseded_by": successors.get(row.id)}) for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _replay(db: Session, project: Project, user: User, payload: DecisionInput) -> ProjectDecision | None:
    saved = db.get(ProjectDecision, str(payload.request_id))
    if saved is None:
        return None
    if (
        saved.project_id != project.id
        or saved.created_by != user.id
        or any(
            getattr(saved, key) != (str(value) if isinstance(value, UUID) else value)
            for key, value in payload.model_dump(exclude={"request_id"}).items()
        )
    ):
        raise HTTPException(409, "Request identifier is unavailable.")
    return saved


@router.post("", response_model=Decision, status_code=201)
def record(
    payload: DecisionInput,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    saved = _replay(db, project, user, payload)
    if saved is not None:
        return saved
    if payload.analysis_id:
        analysis = db.get(ProjectAnalysis, str(payload.analysis_id))
        if analysis is None or analysis.project_id != project.id or analysis.status != "ready":
            raise HTTPException(404, "Completed analysis not found in this project.")
    if payload.supersedes_id:
        previous = db.get(ProjectDecision, str(payload.supersedes_id))
        if previous is None or previous.project_id != project.id:
            raise HTTPException(404, "Decision not found in this project.")
        if db.scalar(select(ProjectDecision.id).where(ProjectDecision.supersedes_id == previous.id)):
            raise HTTPException(409, "This decision already has a newer revision. Refresh the journal.")
    row = ProjectDecision(
        id=str(payload.request_id),
        project_id=project.id,
        created_by=user.id,
        title=payload.title,
        decision=payload.decision,
        rationale=payload.rationale,
        analysis_id=str(payload.analysis_id) if payload.analysis_id else None,
        supersedes_id=str(payload.supersedes_id) if payload.supersedes_id else None,
    )
    db.add(row)
    audit.record(
        db,
        action="project.decision.recorded",
        resource_type="project_decision",
        resource_id=row.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"supersedes_id": row.supersedes_id, "analysis_id": row.analysis_id},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        saved = _replay(db, project, user, payload)
        if saved is not None:
            return saved
        raise HTTPException(409, "A concurrent revision was recorded. Refresh the journal.") from None
    db.refresh(row)
    return row
