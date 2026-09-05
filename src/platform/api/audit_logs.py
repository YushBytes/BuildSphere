from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import Project
from src.platform.repositories import audit_logs as audit_logs_repo
from src.platform.schemas.audit_log import AuditLogRead
from .deps import get_authorized_project, get_db, get_org_membership

router = APIRouter(tags=["platform-audit-logs"])


@router.get("/platform/organizations/{organization_id}/audit-logs", response_model=List[AuditLogRead])
def list_organization_audit_logs(
    organization_id: str, db: Session = Depends(get_db), _membership=Depends(get_org_membership),
):
    return [AuditLogRead.from_model(e) for e in audit_logs_repo.list_for_organization(db, organization_id)]


@router.get("/platform/projects/{project_id}/audit-logs", response_model=List[AuditLogRead])
def list_project_audit_logs(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return [AuditLogRead.from_model(e) for e in audit_logs_repo.list_for_project(db, project.id)]
