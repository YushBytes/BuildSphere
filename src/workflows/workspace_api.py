"""V3 workspace portfolio. Existing identity, membership and project permissions remain authoritative."""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_authorized_project, get_db, get_org_membership
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user
from src.project_intel.portfolio import classify_input, portfolio_page, record_visit

router = APIRouter(tags=["workspace"], dependencies=[Depends(require_api_key)])


class WorkspacePage(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int
    summary: dict[str, int]
    recent: list[dict[str, Any]]
    attention: list[dict[str, Any]]
    activity: list[dict[str, Any]]


@router.get("/platform/organizations/{organization_id}/workspace", response_model=WorkspacePage)
def workspace(
    organization_id: str,
    q: str = Query("", max_length=200),
    state: Literal[
        "all",
        "needs_source",
        "pending_analysis",
        "queued",
        "running",
        "ready",
        "failed",
        "cancelled",
        "cancelling",
        "waiting_approval",
    ] = "all",
    language: str = Query("", max_length=30),
    archived: Literal["active", "archived", "all"] = "active",
    sort: Literal["activity", "updated", "name", "recent"] = "activity",
    limit: int = Query(12, ge=1, le=50),
    offset: int = Query(0, ge=0, le=100000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _membership=Depends(get_org_membership),
) -> dict[str, Any]:
    return portfolio_page(
        db,
        organization_id=organization_id,
        user=user,
        q=q.strip(),
        state=state,
        language=language,
        archived=archived,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/platform/projects/{project_id}/workspace")
def project_workspace(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return portfolio_page(
        db, organization_id=project.organization_id, user=user, project_id=project.id, archived="all", limit=1
    )["items"][0]


class VisitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal[
        "overview",
        "understand",
        "repository",
        "intelligence",
        "code",
        "xray",
        "learn",
        "workflows",
        "quality",
        "recovery",
        "agents",
        "sandbox",
        "delivery",
        "secrets",
        "releases",
        "deployments",
        "artifacts",
        "bench",
    ]
    version_id: str | None = Field(default=None, max_length=36)
    observed_at: datetime


@router.post("/platform/projects/{project_id}/visit", response_model=None)
def visit(
    body: VisitInput,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, bool] | JSONResponse:
    try:
        return record_visit(db, project=project, user=user, **body.model_dump())
    except ValueError:
        return JSONResponse(status_code=422, content={"detail": "Invalid navigation context."})


class EntryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=12000)


@router.post("/platform/organizations/{organization_id}/workspace/classify", response_model=None)
def classify(
    organization_id: str,
    body: EntryInput,
    db: Session = Depends(get_db),
    _membership=Depends(get_org_membership),
) -> dict[str, Any] | JSONResponse:
    try:
        return classify_input(db, organization_id=organization_id, text=body.text)
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
