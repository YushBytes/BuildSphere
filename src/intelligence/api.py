"""
BuildSphere Intelligence HTTP API (versioned): /v1/projects/{project_id}/intelligence/...

Every route sits behind the service API key and the platform's project
authorization (organization membership), so one organization can never
read or write another's Intelligence data. Handlers only translate HTTP to
service calls; business logic lives in IntelligenceService.
"""

import logging
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Generic, Literal, TypeVar

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.llm import (
    LLMAuthenticationError,
    LLMBudgetExceededError,
    LLMCancelledError,
    LLMConfigurationError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user

from .contracts.v1 import IdeaInput, ProjectSpecification, RequirementSet
from .errors import (
    ArtifactNotFound,
    IntelligenceOutputError,
    InvalidResolution,
    PreconditionFailed,
    SnapshotRejected,
    VersionConflict,
)
from .models import IntelligenceArtifact
from .service import IntelligenceService

logger = logging.getLogger("buildsphere.intelligence.api")

router = APIRouter(
    prefix="/v1/projects/{project_id}/intelligence",
    tags=["intelligence"],
    dependencies=[Depends(require_api_key)],
)

T = TypeVar("T")


class ArtifactKind(StrEnum):
    requirements = "requirements"
    clarification_round = "clarification_round"
    srs = "srs"
    feasibility = "feasibility"
    technology = "technology"
    architecture = "architecture"
    specification = "specification"


# ── Response schemas ───────────────────────────────────────────────────────


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class IdeaRevisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    revision: int
    content: IdeaInput
    created_by: str | None
    created_at: datetime


class ArtifactSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    version: int
    schema_version: str
    idea_revision: int
    based_on: dict[str, int]
    generated_by: str
    content_sha256: str
    created_by: str | None
    created_at: datetime
    provider: str | None = None
    model: str | None = None
    usage: dict[str, int | None] | None = None
    warnings: list[str] = Field(default_factory=list)


class ArtifactRead(ArtifactSummary):
    content: dict[str, Any]


class ClarificationAnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    answer: str
    answered_by: str | None
    created_at: datetime


class ClarificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str = Field(validation_alias="key")
    category: str
    question: str
    reason: str
    priority: str
    blocks_architecture: bool
    related_requirement_ids: list[str]
    source: str
    status: str
    dismissal_reason: str | None
    requirements_version: int | None
    answers: list[ClarificationAnswerRead]
    created_at: datetime
    updated_at: datetime


AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
QuestionKey = Annotated[str, StringConstraints(pattern=r"^Q-\d{3,4}$")]


class ClarificationAnswerItem(BaseModel):
    question_id: QuestionKey
    answer: AnswerText


class ClarificationAnswersRequest(BaseModel):
    answers: list[ClarificationAnswerItem] = Field(min_length=1, max_length=50)


class DismissRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    # Required (>= 10 chars) when the question blocks architecture: how it is resolved.
    assumption: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class SpecificationDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    # The canonical hash of the snapshot version the reviewer actually read.
    content_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class SpecificationDecisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    snapshot_id: str
    snapshot_version: int
    content_sha256: str
    canonicalization: str
    decision: str
    note: str | None
    decided_by: str | None
    created_at: datetime


def _summary(row: IntelligenceArtifact, *, with_content: bool):
    meta = row.meta or {}
    data = {
        "id": row.id,
        "kind": row.kind,
        "version": row.version,
        "schema_version": row.schema_version,
        "idea_revision": row.idea_revision,
        "based_on": row.based_on or {},
        "generated_by": row.generated_by,
        "content_sha256": row.content_sha256,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "provider": meta.get("provider"),
        "model": meta.get("model"),
        "usage": meta.get("usage"),
        "warnings": meta.get("warnings") or [],
    }
    return ArtifactRead(**data, content=row.content) if with_content else ArtifactSummary(**data)


def _service(db: Session = Depends(get_db)) -> IntelligenceService:
    return IntelligenceService(db)


Pagination = Annotated[int, Query(ge=1, le=100)]


# ── Idea intake ────────────────────────────────────────────────────────────


@router.put("/idea", response_model=IdeaRevisionRead)
def submit_idea(
    payload: IdeaInput,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    row, created = svc.submit_idea(project, payload, user)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return row


@router.get("/idea", response_model=IdeaRevisionRead)
def get_idea(project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)):
    return svc.latest_idea(project)


@router.get("/idea/revisions", response_model=Page[IdeaRevisionRead])
def list_idea_revisions(
    project: Project = Depends(get_authorized_project),
    svc: IntelligenceService = Depends(_service),
    limit: Pagination = 20,
    offset: int = Query(0, ge=0),
):
    items, total = svc.list_ideas(project, limit=limit, offset=offset)
    return Page[IdeaRevisionRead](
        items=[IdeaRevisionRead.model_validate(i) for i in items], total=total, limit=limit, offset=offset
    )


@router.get("")
def overview(project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)):
    return svc.overview(project)


# ── Clarifications ─────────────────────────────────────────────────────────


@router.post("/clarifications/generate", response_model=list[ClarificationRead], status_code=201)
def generate_clarifications(
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    return svc.generate_clarifications(project, user)


@router.get("/clarifications", response_model=list[ClarificationRead])
def list_clarifications(
    project: Project = Depends(get_authorized_project),
    svc: IntelligenceService = Depends(_service),
    status_filter: Literal["open", "answered", "dismissed"] | None = Query(None, alias="status"),
):
    return svc.list_clarifications(project, status_filter)


@router.post("/clarifications/answers", response_model=list[ClarificationRead])
def answer_clarifications(
    payload: ClarificationAnswersRequest,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    return svc.answer_clarifications(project, [(a.question_id, a.answer) for a in payload.answers], user)


@router.post("/clarifications/{question_id}/dismiss", response_model=ClarificationRead)
def dismiss_clarification(
    question_id: QuestionKey,
    payload: DismissRequest,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    return svc.dismiss_clarification(project, question_id, payload.reason, user, assumption=payload.assumption)


# ── Generation ─────────────────────────────────────────────────────────────

# Declared after the literal /clarifications/... routes: Starlette matches routes in order, and
# /{kind}/generate would otherwise capture /clarifications/generate and reject it with 422.
_GENERATORS = {
    "requirements": IntelligenceService.generate_requirements,
    "srs": IntelligenceService.generate_srs,
    "feasibility": IntelligenceService.generate_feasibility,
    "technology": IntelligenceService.generate_technology,
    "architecture": IntelligenceService.generate_architecture,
}


@router.post("/{kind}/generate", response_model=ArtifactRead, status_code=201)
def generate(
    kind: Literal["requirements", "srs", "feasibility", "technology", "architecture"],
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    return _summary(_GENERATORS[kind](svc, project, user), with_content=True)


@router.put("/requirements", response_model=ArtifactRead, status_code=201)
def save_requirements(
    payload: RequirementSet,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    return _summary(svc.save_requirements(project, payload, user), with_content=True)


# ── Artifacts ──────────────────────────────────────────────────────────────


@router.get("/artifacts/{kind}", response_model=ArtifactRead)
def latest_artifact(
    kind: ArtifactKind, project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)
):
    return _summary(svc.latest_artifact(project, kind.value), with_content=True)


@router.get("/artifacts/{kind}/versions", response_model=Page[ArtifactSummary])
def list_artifact_versions(
    kind: ArtifactKind,
    project: Project = Depends(get_authorized_project),
    svc: IntelligenceService = Depends(_service),
    limit: Pagination = 20,
    offset: int = Query(0, ge=0),
):
    items, total = svc.list_artifact_versions(project, kind.value, limit=limit, offset=offset)
    return Page[ArtifactSummary](
        items=[_summary(i, with_content=False) for i in items], total=total, limit=limit, offset=offset
    )


@router.get("/artifacts/{kind}/versions/{version}", response_model=ArtifactRead)
def artifact_version(
    kind: ArtifactKind,
    version: int,
    project: Project = Depends(get_authorized_project),
    svc: IntelligenceService = Depends(_service),
):
    return _summary(svc.artifact_version(project, kind.value, version), with_content=True)


@router.get("/srs/versions/{version}/markdown", response_class=PlainTextResponse)
def srs_markdown(
    version: int, project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)
):
    return PlainTextResponse(svc.srs_markdown(project, version), media_type="text/markdown; charset=utf-8")


# ── Specification (Intelligence → Boom contract) ───────────────────────────


@router.get("/specification", response_model=ProjectSpecification)
def get_specification(project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)):
    """The current specification assembled from the latest artifacts, with readiness validation."""
    return svc.build_specification(project)


@router.post("/specification/snapshots", response_model=ArtifactRead, status_code=201)
def snapshot_specification(
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    """Freezes the current specification as a versioned artifact (Boom consumes snapshots)."""
    return _summary(svc.snapshot_specification(project, user), with_content=True)


@router.post("/specification/snapshots/{version}/decision", response_model=SpecificationDecisionRead, status_code=201)
def decide_specification(
    version: int,
    payload: SpecificationDecisionRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    svc: IntelligenceService = Depends(_service),
):
    """Approve or reject one exact snapshot version (owner/admin only); binds the decision to its hash."""
    return svc.decide_specification(
        project,
        version,
        decision=payload.decision,
        content_sha256=payload.content_sha256,
        note=payload.note,
        actor=user,
    )


@router.get("/specification/snapshots/{version}/decision", response_model=SpecificationDecisionRead)
def get_specification_decision(
    version: int, project: Project = Depends(get_authorized_project), svc: IntelligenceService = Depends(_service)
):
    approval = svc.approval_for(svc.artifact_version(project, "specification", version))
    if approval is None:
        raise ArtifactNotFound(f"Snapshot v{version} has no decision.")
    return approval


# ── Error mapping ──────────────────────────────────────────────────────────


def _error(status_code: int, code: str, detail: str, headers: dict | None = None, **extra) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail, "code": code, **extra}, headers=headers)


def register_intelligence_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidResolution)
    async def _invalid_resolution(request: Request, exc: InvalidResolution):
        return _error(422, "invalid_resolution", str(exc))

    @app.exception_handler(SnapshotRejected)
    async def _snapshot_rejected(request: Request, exc: SnapshotRejected):
        return _error(409, exc.code.lower(), str(exc))

    @app.exception_handler(PreconditionFailed)
    async def _precondition(request: Request, exc: PreconditionFailed):
        return _error(409, "precondition_failed", str(exc))

    @app.exception_handler(ArtifactNotFound)
    async def _not_found(request: Request, exc: ArtifactNotFound):
        return _error(404, "not_found", str(exc))

    @app.exception_handler(VersionConflict)
    async def _conflict(request: Request, exc: VersionConflict):
        return _error(409, "version_conflict", str(exc))

    @app.exception_handler(LLMBudgetExceededError)
    async def _budget(request: Request, exc: LLMBudgetExceededError):
        # No provider call was made. NO_BUDGET_CONFIGURED is a server-side setup issue, not throttling.
        return _error(429, "budget_exceeded", str(exc), budget_code=exc.code)

    @app.exception_handler(IntelligenceOutputError)
    async def _bad_output(request: Request, exc: IntelligenceOutputError):
        logger.warning("Invalid AI output for %s: %s", exc.task, exc.issues)
        return _error(502, "invalid_ai_output", str(exc), issues=exc.issues)

    @app.exception_handler(LLMError)
    async def _llm(request: Request, exc: LLMError):
        logger.warning("LLM provider error: %s (%s)", type(exc).__name__, exc)
        if isinstance(exc, LLMCancelledError):
            return _error(409, "generation_cancelled", "The generation was cancelled before completing.")
        if isinstance(exc, LLMTimeoutError):
            return _error(504, "ai_provider_timeout", "The AI provider timed out. Try again later.")
        if isinstance(exc, (LLMRateLimitError, LLMUnavailableError)):
            return _error(
                503,
                "ai_provider_unavailable",
                "The AI provider is temporarily unavailable. Try again later.",
                headers={"Retry-After": "30"},
            )
        if isinstance(exc, (LLMConfigurationError, LLMAuthenticationError)):
            return _error(503, "ai_provider_not_configured", "The AI provider is not configured on this server.")
        return _error(502, "ai_provider_error", "The AI provider could not complete the request.")
