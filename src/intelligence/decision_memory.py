"""Bounded current project notes for explicitly opted-in AI context."""

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from src.intelligence.models import ProjectDecision


def current_decisions(db: Session, project_id: str) -> list[ProjectDecision]:
    """Three bounded active notes; prior revisions remain in the journal, outside AI context."""
    successor = aliased(ProjectDecision)
    return list(
        db.scalars(
            select(ProjectDecision)
            .where(
                ProjectDecision.project_id == project_id,
                ~select(successor.id)
                .where(successor.project_id == project_id, successor.supersedes_id == ProjectDecision.id)
                .exists(),
            )
            .order_by(ProjectDecision.created_at.desc(), ProjectDecision.id.desc())
            .limit(3)
        ).all()
    )
