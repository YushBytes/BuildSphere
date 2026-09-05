"""
The Phase 1 boundary between a business description and a platform Project:

    Business Intent -> existing intent parser -> Plugin Manifest -> Project

This is a direct, synchronous service call, not an asynchronous worker —
Phase 1 explicitly does not build the Boom orchestration engine. The point
of running it through a Job record is to establish the *data contract*
a future async worker will use: it will do exactly what this function does
inline, except triggered off a QUEUED job row instead of an HTTP request.

The intent parser itself (src/intent_parser/parser.py) is untouched.
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from src.intent_parser.parser import parse_intent
from src.platform.models import Job, JobStatus, Project, User
from src.platform.repositories import jobs as jobs_repo
from . import audit

JOB_TYPE_INTENT_PARSE = "intent_parse"


def run_intent_parse(db: Session, *, project: Project, description: str, actor: User) -> Job:
    job = jobs_repo.create(db, project_id=project.id, type_=JOB_TYPE_INTENT_PARSE, input_={"description": description})
    db.commit()

    job.status = JobStatus.RUNNING
    job.started_at = datetime.now(timezone.utc)
    db.commit()

    try:
        manifest = parse_intent(description)
        job.result = manifest
        job.status = JobStatus.SUCCEEDED
    except Exception as e:
        job.error = str(e)[:2000]
        job.status = JobStatus.FAILED
    finally:
        job.completed_at = datetime.now(timezone.utc)

    audit.record(
        db, action="job.completed", resource_type="job", resource_id=job.id,
        organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        metadata={"job_type": JOB_TYPE_INTENT_PARSE, "status": job.status.value},
    )
    db.commit()
    db.refresh(job)
    return job
