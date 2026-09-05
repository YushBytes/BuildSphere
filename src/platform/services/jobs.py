from typing import List

from sqlalchemy.orm import Session

from src.platform.models import Job, Project, User
from src.platform.repositories import jobs as jobs_repo
from . import audit
from .errors import NotFoundError


def create_job(db: Session, *, project: Project, type_: str, input_: dict, actor: User) -> Job:
    job = jobs_repo.create(db, project_id=project.id, type_=type_, input_=input_)
    audit.record(
        db, action="job.created", resource_type="job", resource_id=job.id,
        organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        metadata={"job_type": type_},
    )
    db.commit()
    db.refresh(job)
    return job


def get_job(db: Session, job_id: str) -> Job:
    job = jobs_repo.get_by_id(db, job_id)
    if job is None:
        raise NotFoundError(f"Job {job_id} not found.")
    return job


def list_jobs(db: Session, project: Project) -> List[Job]:
    return jobs_repo.list_for_project(db, project.id)
