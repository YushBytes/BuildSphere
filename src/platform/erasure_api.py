"""Owner confirmation and durable access fencing for project erasure."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.database import get_db
from src.platform.erasure_inventory import inventory
from src.platform.models import MembershipRole, Project, ProjectErasure, User
from src.platform.services import audit
from src.platform.services.auth import get_current_user
from src.platform.services.authorization import require_membership
from src.platform.services.errors import ConflictError, ForbiddenError, NotFoundError

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["project-erasure"])


class ErasureConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_project_id: UUID
    acknowledge_retention: bool


def _owner(db: Session, organization_id: str, user: User) -> None:
    if require_membership(db, organization_id=organization_id, user=user).role != MembershipRole.OWNER:
        raise ForbiddenError("Only an organization owner can manage permanent project erasure.")


def _receipt(row: ProjectErasure) -> dict:
    return {
        "id": row.id,
        "target_project_id": row.target_project_id,
        "stage": row.stage,
        "requested_at": row.requested_at,
        "completed_at": row.completed_at,
        "retention": "Organization audit records and authorized backups follow separate retention policies.",
    }


@router.post("/platform/projects/{project_id}/erasure", status_code=202)
def confirm_erasure(
    project_id: UUID,
    confirmation: ErasureConfirmation,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project = db.get(Project, str(project_id))
    if not project:
        raise NotFoundError("Project not found.")
    _owner(db, project.organization_id, user)
    if confirmation.target_project_id != project_id or not confirmation.acknowledge_retention:
        raise ConflictError("Confirm the exact project ID and acknowledge audit and backup retention.")
    existing = db.scalar(select(ProjectErasure).where(ProjectErasure.target_project_id == project.id))
    if existing:
        response.headers["Cache-Control"] = "private, no-store"
        return _receipt(existing)
    if not project.is_archived:
        raise ConflictError("Archive the project and stop active work before confirming erasure.")
    report = inventory(db, project)
    if report["missing_schema_tables"] or any(report["active_or_unclean_work"].values()):
        raise ConflictError("Required schema verification or active-job cleanup is incomplete.")
    row = ProjectErasure(
        target_project_id=project.id,
        organization_id=project.organization_id,
        requested_by=user.id,
        requested_at=datetime.now(UTC),
        stage="fenced",
    )
    db.add(row)
    try:
        db.flush()
        audit.record(
            db,
            action="project.erasure_confirmed",
            resource_type="project_erasure",
            resource_id=row.id,
            organization_id=project.organization_id,
            user_id=user.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("An erasure request already exists. Refresh the receipt.") from None
    response.headers["Cache-Control"] = "private, no-store"
    return _receipt(row)


@router.get("/platform/organizations/{organization_id}/project-erasures/{project_id}")
def erasure_status(
    organization_id: UUID,
    project_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owner(db, str(organization_id), user)
    row = db.scalar(
        select(ProjectErasure).where(
            ProjectErasure.organization_id == str(organization_id), ProjectErasure.target_project_id == str(project_id)
        )
    )
    if not row:
        raise NotFoundError("Erasure receipt not found.")
    response.headers["Cache-Control"] = "private, no-store"
    return _receipt(row)


@router.get("/platform/organizations/{organization_id}/project-erasures")
def erasure_history(
    organization_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owner(db, str(organization_id), user)
    rows = db.scalars(
        select(ProjectErasure)
        .where(ProjectErasure.organization_id == str(organization_id))
        .order_by(ProjectErasure.requested_at.desc(), ProjectErasure.id.desc())
        .limit(50)
    )
    response.headers["Cache-Control"] = "private, no-store"
    return {"items": [_receipt(row) for row in rows]}
