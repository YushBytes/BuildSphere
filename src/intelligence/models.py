"""
Persistence for BuildSphere Intelligence (see ADR-004).

- IdeaRevision: immutable revisions of the user's original input.
- IntelligenceArtifact: immutable, versioned JSON documents (requirements,
  SRS, feasibility, technology, architecture, clarification rounds,
  specification snapshots), each recording what it was derived from.
- ClarificationQuestion / ClarificationAnswer: relational, because questions
  change state individually and answers keep their history.

Everything belongs to a platform Project, and through it to an
Organization; tenant isolation is enforced by the platform's project
authorization before any of these rows are read or written. Kind/status
columns are strings validated by the Pydantic contracts, not DB enums.
"""
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IdeaRevision(UUIDPKMixin, Base):
    __tablename__ = "intelligence_idea_revisions"
    __table_args__ = (UniqueConstraint("project_id", "revision", name="uq_intelligence_idea_project_revision"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class IntelligenceArtifact(UUIDPKMixin, Base):
    __tablename__ = "intelligence_artifacts"
    __table_args__ = (
        UniqueConstraint("project_id", "kind", "version", name="uq_intelligence_artifact_project_kind_version"),
        Index("ix_intelligence_artifacts_project_kind", "project_id", "kind"),
        Index("ix_intelligence_artifacts_project_created", "project_id", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)
    idea_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    based_on: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # "llm" | "user" | "system"
    generated_by: Mapped[str] = mapped_column(String(20), nullable=False)
    # provider, model, token usage, attempts, warnings (never prompts or raw output)
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ClarificationQuestion(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "intelligence_clarification_questions"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_intelligence_question_project_key"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(10), nullable=False)  # "Q-001"
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False)
    blocks_architecture: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    related_requirement_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)  # "rule" | "llm"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", index=True)
    dismissal_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requirements_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    answers: Mapped[List["ClarificationAnswer"]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="ClarificationAnswer.created_at"
    )

    @property
    def latest_answer(self) -> Optional[str]:
        return self.answers[-1].answer if self.answers else None


class ClarificationAnswer(UUIDPKMixin, Base):
    __tablename__ = "intelligence_clarification_answers"

    question_id: Mapped[str] = mapped_column(
        ForeignKey("intelligence_clarification_questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    answered_by: Mapped[Optional[str]] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    question: Mapped["ClarificationQuestion"] = relationship(back_populates="answers")
