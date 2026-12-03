"""Read-only access to legacy (pre-Phase 3) Boom runs, kept as history."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.boom.models import BoomRun


def get_by_id(db: Session, run_id: str) -> BoomRun | None:
    return db.get(BoomRun, run_id)


def list_for_project(db: Session, project_id: str) -> list[BoomRun]:
    return list(
        db.execute(
            select(BoomRun).where(BoomRun.project_id == project_id).order_by(BoomRun.created_at.desc())
        ).scalars()
    )
