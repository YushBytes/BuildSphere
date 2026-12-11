"""
Project CRUD plus the Phase 1 lifecycle foundation.

Only the database representation and safe state transitions are
implemented here — nothing actually builds or deploys anything.
"""
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from src.platform.models import Project, ProjectStatus, User
from src.platform.repositories import projects as projects_repo
from src.security import slugify
from . import audit
from .errors import ConflictError

# Allowed status transitions. A status is always allowed to stay the same
# (a no-op update); anything not listed here is rejected.
_ALLOWED_TRANSITIONS = {
    ProjectStatus.DRAFT: {ProjectStatus.BUILDING},
    ProjectStatus.BUILDING: {ProjectStatus.READY, ProjectStatus.FAILED},
    ProjectStatus.READY: {ProjectStatus.BUILDING, ProjectStatus.DEPLOYED},
    ProjectStatus.FAILED: {ProjectStatus.BUILDING},
    ProjectStatus.DEPLOYED: {ProjectStatus.BUILDING},
}


def _unique_slug(db: Session, organization_id: str, base: str) -> str:
    slug = slugify(base, default="project")
    candidate = slug
    suffix = 2
    while projects_repo.get_by_org_and_slug(db, organization_id=organization_id, slug=candidate) is not None:
        candidate = f"{slug}-{suffix}"
        suffix += 1
    return candidate


def create_project(
    db: Session, *, organization_id: str, name: str, slug: Optional[str],
    description: Optional[str], actor: User,
) -> Project:
    if slug:
        slug = slugify(slug, default="project")
        if projects_repo.get_by_org_and_slug(db, organization_id=organization_id, slug=slug) is not None:
            raise ConflictError(f"Project slug {slug!r} is already in use in this organization.")
    else:
        slug = _unique_slug(db, organization_id, name)

    project = projects_repo.create(
        db, organization_id=organization_id, name=name, slug=slug, description=description
    )
    audit.record(
        db, action="project.created", resource_type="project", resource_id=project.id,
        organization_id=organization_id, project_id=project.id, user_id=actor.id,
    )
    db.commit()
    db.refresh(project)
    return project


def list_projects(db: Session, organization_id: str, *, include_archived: bool = False, limit: int | None = None) -> List[Project]:
    return projects_repo.list_for_organization(db, organization_id, include_archived=include_archived, limit=limit)


def _apply_status_transition(project: Project, new_status: ProjectStatus) -> None:
    if new_status == project.status:
        return
    allowed = _ALLOWED_TRANSITIONS.get(project.status, set())
    if new_status not in allowed:
        raise ConflictError(
            f"Cannot transition project from {project.status.value!r} to {new_status.value!r}."
        )
    project.status = new_status


def update_project(
    db: Session, *, project: Project, name: Optional[str] = None,
    description: Optional[str] = None, status: Optional[ProjectStatus] = None, actor: User,
) -> Project:
    if project.is_archived:
        raise ConflictError("Cannot update an archived project.")

    changed_fields = []
    if name is not None and name != project.name:
        project.name = name
        changed_fields.append("name")
    if description is not None and description != project.description:
        project.description = description
        changed_fields.append("description")
    if status is not None and status != project.status:
        _apply_status_transition(project, status)
        changed_fields.append("status")

    if changed_fields:
        audit.record(
            db, action="project.updated", resource_type="project", resource_id=project.id,
            organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
            metadata={"changed_fields": changed_fields},
        )
    db.commit()
    db.refresh(project)
    return project


def archive_project(db: Session, *, project: Project, actor: User) -> Project:
    if not project.is_archived:
        project.archived_at = datetime.now(timezone.utc)
        audit.record(
            db, action="project.archived", resource_type="project", resource_id=project.id,
            organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        )
        db.commit()
        db.refresh(project)
    return project


def restore_project(db: Session, *, project: Project, actor: User) -> Project:
    """Restore the existing retained project; never duplicate or delete its resources."""
    if project.is_archived:
        project.archived_at = None
        audit.record(
            db, action="project.restored", resource_type="project", resource_id=project.id,
            organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        )
        db.commit()
        db.refresh(project)
    return project
