"""
Job records (read-only history).

Creating arbitrary jobs and the synchronous intent-parse job were retired in
Phase 3: work is now submitted as Boom runs of registered workflows, never
as free-form job types without a handler.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import Job, Project
from src.platform.schemas.job import JobRead
from src.platform.services import jobs as jobs_service

from .deps import get_authorized_project, get_db, get_job_with_access
from .retired import BRIEF_RUNS, gone

router = APIRouter(tags=["platform-jobs"])


@router.get("/platform/projects/{project_id}/jobs", response_model=list[JobRead])
def list_jobs(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return jobs_service.list_jobs(db, project)


@router.get("/platform/jobs/{job_id}", response_model=JobRead)
def get_job(job: Job = Depends(get_job_with_access)):
    return job


@router.post("/platform/projects/{project_id}/jobs", include_in_schema=False)
def create_job_retired():
    return gone("Creating arbitrary jobs", "POST /v1/projects/{project_id}/runs (registered workflows only)")


@router.post("/platform/projects/{project_id}/intent", include_in_schema=False)
def parse_project_intent_retired():
    return gone("Synchronous intent parsing", BRIEF_RUNS)
