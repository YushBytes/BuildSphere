from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import Project


def create(db: Session, *, organization_id: str, name: str, slug: str, description: Optional[str]) -> Project:
    project = Project(organization_id=organization_id, name=name, slug=slug, description=description)
    db.add(project)
    db.flush()
    return project


def get_by_id(db: Session, project_id: str) -> Optional[Project]:
    return db.get(Project, project_id)


def get_by_org_and_slug(db: Session, *, organization_id: str, slug: str) -> Optional[Project]:
    return db.execute(
        select(Project).where(Project.organization_id == organization_id, Project.slug == slug)
    ).scalar_one_or_none()


def list_for_organization(db: Session, organization_id: str, *, include_archived: bool = False, limit: int | None = None) -> List[Project]:
    stmt = select(Project).where(Project.organization_id == organization_id)
    if not include_archived:
        stmt = stmt.where(Project.archived_at.is_(None))
    stmt = stmt.order_by(Project.created_at, Project.id)
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(db.execute(stmt).scalars())
