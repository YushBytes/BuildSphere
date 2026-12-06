"""Shared FastAPI dependencies for platform routers."""
from fastapi import Depends
from sqlalchemy.orm import Session

from src.boom.models import BoomRun
from src.boom.repositories import runs as boom_runs_repo
from src.config import get_settings
from src.platform import ratelimit
from src.platform.database import get_db
from src.platform.models import Job, OrganizationMembership, Project, User
from src.platform.services.auth import get_current_user
from src.platform.services import authorization
from src.platform.services.errors import NotFoundError
from src.platform.repositories import jobs as jobs_repo

__all__ = [
    "get_db", "get_current_user", "get_org_membership", "get_authorized_project", "get_admin_project",
    "get_job_with_access", "get_run_with_access",
]


def get_org_membership(
    organization_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> OrganizationMembership:
    membership = authorization.require_membership(db, organization_id=organization_id, user=user)
    ratelimit.check(f"org:{organization_id}", get_settings().rate_limit_org_per_minute)
    return membership


def get_authorized_project(
    project_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> Project:
    project = authorization.require_project_access(db, project_id=project_id, user=user)
    ratelimit.check(f"org:{project.organization_id}", get_settings().rate_limit_org_per_minute)
    return project


def get_admin_project(
    project_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> Project:
    """Project access restricted to OWNER/ADMIN — for settings, status, archive and plugin changes."""
    project = authorization.require_project_admin(db, project_id=project_id, user=user)
    ratelimit.check(f"org:{project.organization_id}", get_settings().rate_limit_org_per_minute)
    return project


def get_job_with_access(
    job_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> Job:
    job = jobs_repo.get_by_id(db, job_id)
    if job is None:
        raise NotFoundError(f"Job {job_id} not found.")
    authorization.require_project_access(db, project_id=job.project_id, user=user)
    return job


def get_run_with_access(
    project_id: str, run_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> BoomRun:
    project = authorization.require_project_access(db, project_id=project_id, user=user)
    run = boom_runs_repo.get_by_id(db, run_id)
    if run is None or run.project_id != project.id:
        raise NotFoundError(f"Run {run_id} not found.")
    return run
