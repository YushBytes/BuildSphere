"""
Project secrets API (Phase 12, ADR-020). Owner/admin only; values are write-only (accepted on create and rotate,
never returned, never logged, never audited).

- GET    /v1/projects/{project_id}/secrets                     metadata of the project's secrets
- POST   /v1/projects/{project_id}/secrets                     {name, purpose, value, environment_id?} -> 201
- POST   /v1/projects/{project_id}/secrets/{id}/rotate         {value}
- POST   /v1/projects/{project_id}/secrets/{id}/revoke         {reason}
- DELETE /v1/projects/{project_id}/secrets/{id}
- GET    /v1/secrets/provider                                  provider name and whether it is production grade
"""

from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_admin_project, get_current_user, get_db
from src.platform.models import Project, User

from . import service
from .models import PlatformSecret
from .stores import get_store

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["secrets"])


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SecretCreate(_Strict):
    name: str = Field(min_length=1, max_length=80)
    purpose: Literal["repository", "deployment", "provider", "other"]
    value: str = Field(min_length=1, max_length=65536, repr=False)
    environment_id: str | None = Field(default=None, max_length=36)


class SecretRotate(_Strict):
    value: str = Field(min_length=1, max_length=65536, repr=False)


class SecretRevoke(_Strict):
    reason: str = Field(min_length=3, max_length=200)


def _error(exc: service.SecretError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code.lower(), "detail": exc.message})


@router.get("/v1/secrets/provider")
def provider(user: User = Depends(get_current_user)) -> dict:
    store = get_store()
    return {"provider": store.name, "production_grade": store.production_grade, "configured": store.name != "disabled"}


@router.get("/v1/projects/{project_id}/secrets")
def list_secrets(project: Project = Depends(get_admin_project), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(PlatformSecret)
        .where(PlatformSecret.project_id == project.id, PlatformSecret.state != "deleted")
        .order_by(PlatformSecret.name)
    ).scalars()
    return {"items": [service.view(s) for s in rows]}


@router.post("/v1/projects/{project_id}/secrets", status_code=201)
def create_secret(
    body: SecretCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.environment_id is not None:
        from src.delivery.models import DeliveryEnvironment

        env = db.get(DeliveryEnvironment, body.environment_id)
        if env is None or env.project_id != project.id:
            return JSONResponse(
                status_code=404, content={"code": "environment_not_found", "detail": "Environment not found."}
            )
    try:
        s = service.create(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            environment_id=body.environment_id,
            name=body.name,
            purpose=body.purpose,
            value=body.value,
            user_id=user.id,
        )
    except service.SecretError as exc:
        db.rollback()
        return _error(exc)
    return service.view(s)


@router.post("/v1/projects/{project_id}/secrets/{secret_id}/rotate")
def rotate_secret(
    secret_id: str,
    body: SecretRotate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        s = service.rotate(
            db,
            secret_id,
            organization_id=project.organization_id,
            project_id=project.id,
            value=body.value,
            user_id=user.id,
        )
    except service.SecretError as exc:
        db.rollback()
        return _error(exc)
    return service.view(s)


@router.post("/v1/projects/{project_id}/secrets/{secret_id}/revoke")
def revoke_secret(
    secret_id: str,
    body: SecretRevoke,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        s = service.revoke(
            db,
            secret_id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user.id,
            reason=body.reason,
        )
    except service.SecretError as exc:
        db.rollback()
        return _error(exc)
    return service.view(s)


@router.delete("/v1/projects/{project_id}/secrets/{secret_id}", status_code=204)
def delete_secret(
    secret_id: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service.delete(db, secret_id, organization_id=project.organization_id, project_id=project.id, user_id=user.id)
    except service.SecretError as exc:
        db.rollback()
        return _error(exc)
    return Response(status_code=204)
