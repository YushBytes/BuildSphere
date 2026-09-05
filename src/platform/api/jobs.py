from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import Job, Project, User
from src.platform.schemas.job import IntentParseRequest, JobCreate, JobRead
from src.platform.services import intent as intent_service
from src.platform.services import jobs as jobs_service
from src.platform.services.auth import get_current_user
from .deps import get_authorized_project, get_db, get_job_with_access

router = APIRouter(tags=["platform-jobs"])


@router.post("/platform/projects/{project_id}/jobs", response_model=JobRead, status_code=201)
def create_job(
    payload: JobCreate, db: Session = Depends(get_db),
    project: Project = Depends(get_authorized_project), current_user: User = Depends(get_current_user),
):
    return jobs_service.create_job(db, project=project, type_=payload.type, input_=payload.input, actor=current_user)


@router.get("/platform/projects/{project_id}/jobs", response_model=List[JobRead])
def list_jobs(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return jobs_service.list_jobs(db, project)


@router.get("/platform/jobs/{job_id}", response_model=JobRead)
def get_job(job: Job = Depends(get_job_with_access)):
    return job


@router.post("/platform/projects/{project_id}/intent", response_model=JobRead)
def parse_project_intent(
    payload: IntentParseRequest, db: Session = Depends(get_db),
    project: Project = Depends(get_authorized_project), current_user: User = Depends(get_current_user),
):
    """
    Runs the existing intent parser against `description` synchronously and
    records the result as a completed Job — the data contract a future
    async Boom-engine worker will reuse. See src/platform/services/intent.py.
    """
    return intent_service.run_intent_parse(db, project=project, description=payload.description, actor=current_user)
