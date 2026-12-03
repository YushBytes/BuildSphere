"""Data access for Intelligence. The only module that queries Intelligence tables."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import (
    ClarificationAnswer,
    ClarificationQuestion,
    IdeaRevision,
    IntelligenceArtifact,
    SpecificationApproval,
)

# ── Ideas ──────────────────────────────────────────────────────────────────


def latest_idea(db: Session, project_id: str) -> IdeaRevision | None:
    return db.execute(
        select(IdeaRevision)
        .where(IdeaRevision.project_id == project_id)
        .order_by(IdeaRevision.revision.desc())
        .limit(1)
    ).scalar_one_or_none()


def list_ideas(db: Session, project_id: str, *, limit: int, offset: int) -> tuple[list[IdeaRevision], int]:
    base = select(IdeaRevision).where(IdeaRevision.project_id == project_id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    items = db.execute(base.order_by(IdeaRevision.revision.desc()).limit(limit).offset(offset)).scalars().all()
    return list(items), total


def add_idea(db: Session, **kwargs) -> IdeaRevision:
    idea = IdeaRevision(**kwargs)
    db.add(idea)
    db.flush()
    return idea


# ── Artifacts ──────────────────────────────────────────────────────────────


def latest_artifact(db: Session, project_id: str, kind: str) -> IntelligenceArtifact | None:
    return db.execute(
        select(IntelligenceArtifact)
        .where(IntelligenceArtifact.project_id == project_id, IntelligenceArtifact.kind == kind)
        .order_by(IntelligenceArtifact.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def get_artifact(db: Session, project_id: str, kind: str, version: int) -> IntelligenceArtifact | None:
    return db.execute(
        select(IntelligenceArtifact).where(
            IntelligenceArtifact.project_id == project_id,
            IntelligenceArtifact.kind == kind,
            IntelligenceArtifact.version == version,
        )
    ).scalar_one_or_none()


def list_artifacts(
    db: Session, project_id: str, kind: str, *, limit: int, offset: int
) -> tuple[list[IntelligenceArtifact], int]:
    base = select(IntelligenceArtifact).where(
        IntelligenceArtifact.project_id == project_id, IntelligenceArtifact.kind == kind
    )
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    items = db.execute(base.order_by(IntelligenceArtifact.version.desc()).limit(limit).offset(offset)).scalars().all()
    return list(items), total


def next_artifact_version(db: Session, project_id: str, kind: str) -> int:
    current = db.execute(
        select(func.max(IntelligenceArtifact.version)).where(
            IntelligenceArtifact.project_id == project_id, IntelligenceArtifact.kind == kind
        )
    ).scalar_one()
    return (current or 0) + 1


def add_artifact(db: Session, **kwargs) -> IntelligenceArtifact:
    artifact = IntelligenceArtifact(**kwargs)
    db.add(artifact)
    db.flush()
    return artifact


def count_llm_generations_since(db: Session, project_id: str, since: datetime) -> int:
    return db.execute(
        select(func.count())
        .select_from(IntelligenceArtifact)
        .where(
            IntelligenceArtifact.project_id == project_id,
            IntelligenceArtifact.generated_by == "llm",
            IntelligenceArtifact.created_at >= since,
        )
    ).scalar_one()


# ── Clarifications ─────────────────────────────────────────────────────────


def list_questions(db: Session, project_id: str, *, status: str | None = None) -> list[ClarificationQuestion]:
    stmt = (
        select(ClarificationQuestion)
        .where(ClarificationQuestion.project_id == project_id)
        .options(selectinload(ClarificationQuestion.answers))
        .order_by(ClarificationQuestion.key)
    )
    if status is not None:
        stmt = stmt.where(ClarificationQuestion.status == status)
    return list(db.execute(stmt).scalars().all())


def get_question(db: Session, project_id: str, key: str) -> ClarificationQuestion | None:
    return db.execute(
        select(ClarificationQuestion)
        .where(ClarificationQuestion.project_id == project_id, ClarificationQuestion.key == key)
        .options(selectinload(ClarificationQuestion.answers))
    ).scalar_one_or_none()


def count_questions(db: Session, project_id: str) -> int:
    return db.execute(
        select(func.count()).select_from(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)
    ).scalar_one()


def add_question(db: Session, **kwargs) -> ClarificationQuestion:
    question = ClarificationQuestion(**kwargs)
    db.add(question)
    db.flush()
    return question


def add_answer(db: Session, question: ClarificationQuestion, **kwargs) -> ClarificationAnswer:
    # Appended through the relationship (not added standalone) so an already
    # loaded `question.answers` collection stays in sync: sessions use
    # expire_on_commit=False, so a stale collection would otherwise hide the answer.
    answer = ClarificationAnswer(**kwargs)
    question.answers.append(answer)
    db.flush()
    return answer


def artifact_by_producer(db: Session, project_id: str, kind: str, task_id: str) -> IntelligenceArtifact | None:
    return db.execute(
        select(IntelligenceArtifact)
        .where(
            IntelligenceArtifact.project_id == project_id,
            IntelligenceArtifact.kind == kind,
            IntelligenceArtifact.producer_task_id == task_id,
        )
        .order_by(IntelligenceArtifact.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def count_resolutions(db: Session, project_id: str) -> int:
    """Answers + dismissals recorded for the project's clarification questions (monotonic)."""
    return db.execute(
        select(func.count())
        .select_from(ClarificationAnswer)
        .join(ClarificationQuestion, ClarificationAnswer.question_id == ClarificationQuestion.id)
        .where(ClarificationQuestion.project_id == project_id)
    ).scalar_one()


def approval_for_snapshot(db: Session, snapshot_id: str) -> SpecificationApproval | None:
    return db.execute(
        select(SpecificationApproval).where(SpecificationApproval.snapshot_id == snapshot_id)
    ).scalar_one_or_none()


def add_approval(db: Session, **kwargs) -> SpecificationApproval:
    approval = SpecificationApproval(**kwargs)
    db.add(approval)
    db.flush()
    return approval
