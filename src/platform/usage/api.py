"""
Budget administration and usage visibility (ADR-008).

- Budgets are managed by organization OWNER/ADMIN only.
- Project usage is visible to any member of the project's organization.
- Scope ids are validated: a project, run or task budget must belong to the
  organization in the path, so one tenant can never set or read limits on
  another tenant's resources.
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine.models import Task, WorkflowRun
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services import authorization
from src.platform.services.auth import get_current_user
from src.platform.services.errors import ForbiddenError, NotFoundError

from . import service

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["usage"])


class BudgetWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope_type: Literal["organization", "project", "member", "run", "task"]
    # organization: omit (the org in the path). project/run/task: that resource's id. member: the user id.
    scope_id: str | None = Field(default=None, max_length=36)
    period: Literal["hour", "day", "month", "total"]
    limit_requests: int | None = Field(default=None, ge=0)
    limit_tokens: int | None = Field(default=None, ge=0)
    limit_cost_micros: int | None = Field(default=None, ge=0)
    enabled: bool = True

    @model_validator(mode="after")
    def _scope_id(self) -> "BudgetWrite":
        if self.scope_type != "organization" and not self.scope_id:
            raise ValueError("scope_id is required for this scope_type")
        return self


class BudgetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    scope_type: str
    scope_id: str
    period: str
    limit_requests: int | None
    limit_tokens: int | None
    limit_cost_micros: int | None
    enabled: bool
    updated_by: str | None
    updated_at: datetime


class LedgerEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str | None
    user_id: str | None
    run_id: str | None
    task_id: str | None
    attempt_number: int | None
    provider: str
    model: str
    status: str
    outcome: str | None
    failure_category: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_micros: int | None
    cost_known: bool
    usage_estimated: bool
    started_at: datetime
    completed_at: datetime | None


class UsageWindow(BaseModel):
    requests: int
    tokens: int
    cost_micros: int


class ProjectUsage(BaseModel):
    summary: dict[str, UsageWindow]
    entries_with_unknown_cost: int
    total: int
    limit: int
    offset: int
    entries: list[LedgerEntryRead]


def _require_org_admin(db: Session, organization_id: str, user: User) -> None:
    membership = authorization.require_membership(db, organization_id=organization_id, user=user)
    if membership.role not in authorization.PROJECT_ADMIN_ROLES:
        raise ForbiddenError("Only organization owners and admins can manage budgets.")


def _resolve_scope_id(db: Session, organization_id: str, payload: BudgetWrite) -> str:
    if payload.scope_type == "organization":
        return organization_id
    scope_id = payload.scope_id or ""
    owner_org: str | None = None
    if payload.scope_type == "project":
        project = db.get(Project, scope_id)
        owner_org = project.organization_id if project else None
    elif payload.scope_type == "run":
        run = db.get(WorkflowRun, scope_id)
        owner_org = run.organization_id if run else None
    elif payload.scope_type == "task":
        task = db.get(Task, scope_id)
        run = db.get(WorkflowRun, task.run_id) if task else None
        owner_org = run.organization_id if run else None
    else:  # member
        authorization.require_membership(db, organization_id=organization_id, user=_user_or_404(db, scope_id))
        return f"{organization_id}:{scope_id}"
    if owner_org != organization_id:
        raise NotFoundError(f"{payload.scope_type} {scope_id} not found in this organization.")
    return scope_id


def _user_or_404(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"User {user_id} not found.")
    return user


@router.put("/platform/organizations/{organization_id}/budgets", response_model=BudgetRead)
def put_budget(
    organization_id: str,
    payload: BudgetWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_org_admin(db, organization_id, user)
    scope_id = _resolve_scope_id(db, organization_id, payload)
    return service.upsert_budget(
        db,
        organization_id=organization_id,
        scope_type=payload.scope_type,
        scope_id=scope_id,
        period=payload.period,
        limit_requests=payload.limit_requests,
        limit_tokens=payload.limit_tokens,
        limit_cost_micros=payload.limit_cost_micros,
        enabled=payload.enabled,
        actor_id=user.id,
    )


@router.get("/platform/organizations/{organization_id}/budgets", response_model=list[BudgetRead])
def get_budgets(organization_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    authorization.require_membership(db, organization_id=organization_id, user=user)
    return service.list_budgets(db, organization_id)


@router.get("/platform/organizations/{organization_id}/usage")
def get_organization_usage(organization_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Phase 12: organization totals (owner/admin), separating estimated usage and unknown cost from reported usage."""
    _require_org_admin(db, organization_id, user)
    return service.organization_usage(db, organization_id)


@router.get("/v1/projects/{project_id}/usage", response_model=ProjectUsage)
def get_project_usage(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.project_usage(db, project.id, limit=limit, offset=offset)
