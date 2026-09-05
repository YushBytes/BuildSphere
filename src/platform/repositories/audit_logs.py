from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import AuditLog


def create(
    db: Session, *, action: str, resource_type: str, resource_id: str,
    organization_id: Optional[str] = None, user_id: Optional[str] = None,
    project_id: Optional[str] = None, metadata: Optional[dict] = None,
) -> AuditLog:
    entry = AuditLog(
        action=action, resource_type=resource_type, resource_id=resource_id,
        organization_id=organization_id, user_id=user_id, project_id=project_id,
        metadata_=metadata or {},
    )
    db.add(entry)
    db.flush()
    return entry


def list_for_organization(db: Session, organization_id: str) -> List[AuditLog]:
    return list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.organization_id == organization_id)
            .order_by(AuditLog.created_at.desc())
        ).scalars()
    )


def list_for_project(db: Session, project_id: str) -> List[AuditLog]:
    return list(
        db.execute(
            select(AuditLog).where(AuditLog.project_id == project_id).order_by(AuditLog.created_at.desc())
        ).scalars()
    )
