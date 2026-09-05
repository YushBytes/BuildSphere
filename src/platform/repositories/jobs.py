from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import Job


def create(db: Session, *, project_id: str, type_: str, input_: dict) -> Job:
    job = Job(project_id=project_id, type=type_, input=input_)
    db.add(job)
    db.flush()
    return job


def get_by_id(db: Session, job_id: str) -> Optional[Job]:
    return db.get(Job, job_id)


def list_for_project(db: Session, project_id: str) -> List[Job]:
    return list(
        db.execute(select(Job).where(Job.project_id == project_id).order_by(Job.created_at.desc())).scalars()
    )
