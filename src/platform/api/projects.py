from typing import List

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from src.platform.erasure_inventory import inventory
from src.platform.models import MembershipRole, Project, User
from src.platform.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from src.platform.services import projects as projects_service
from src.platform.services.auth import get_current_user
from src.platform.services.authorization import require_membership
from src.platform.services.errors import ForbiddenError
from .deps import get_admin_project, get_authorized_project, get_db, get_org_membership

router = APIRouter(tags=["platform-projects"])


@router.get("/platform/projects/{project_id}/erasure-inventory")
def get_erasure_inventory(
    response: Response,
    db: Session = Depends(get_db),
    project: Project = Depends(get_authorized_project),
    current_user: User = Depends(get_current_user),
):
    membership = require_membership(db, organization_id=project.organization_id, user=current_user)
    if membership.role != MembershipRole.OWNER:
        raise ForbiddenError("Only an organization owner can inspect the project erasure inventory.")
    response.headers["Cache-Control"] = "private, no-store"
    return inventory(db, project)


@router.post("/platform/organizations/{organization_id}/projects", response_model=ProjectRead, status_code=201)
def create_project(
    organization_id: str, payload: ProjectCreate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user), _membership=Depends(get_org_membership),
):
    return projects_service.create_project(
        db, organization_id=organization_id, name=payload.name, slug=payload.slug,
        description=payload.description, actor=current_user,
    )


@router.get("/platform/organizations/{organization_id}/projects", response_model=List[ProjectRead])
def list_projects(
    organization_id: str, include_archived: bool = Query(False), db: Session = Depends(get_db),
    _membership=Depends(get_org_membership),
    limit: int | None = Query(None, ge=1, le=100),
):
    return projects_service.list_projects(db, organization_id, include_archived=include_archived, limit=limit)


@router.get("/platform/projects/{project_id}", response_model=ProjectRead)
def get_project(project: Project = Depends(get_authorized_project)):
    return project


@router.patch("/platform/projects/{project_id}", response_model=ProjectRead)
def update_project(
    payload: ProjectUpdate, db: Session = Depends(get_db),
    project: Project = Depends(get_admin_project), current_user: User = Depends(get_current_user),
):
    return projects_service.update_project(
        db, project=project, name=payload.name, description=payload.description,
        status=payload.status, actor=current_user,
    )


@router.post("/platform/projects/{project_id}/archive", response_model=ProjectRead)
def archive_project(
    db: Session = Depends(get_db), project: Project = Depends(get_admin_project),
    current_user: User = Depends(get_current_user),
):
    return projects_service.archive_project(db, project=project, actor=current_user)


@router.post("/platform/projects/{project_id}/restore", response_model=ProjectRead)
def restore_project(
    db: Session = Depends(get_db), project: Project = Depends(get_admin_project),
    current_user: User = Depends(get_current_user),
):
    return projects_service.restore_project(db, project=project, actor=current_user)
