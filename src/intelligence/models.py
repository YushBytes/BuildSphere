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

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


def _utcnow() -> datetime:
    return datetime.now(UTC)


class CopilotTurn(UUIDPKMixin, Base):
    __tablename__ = "copilot_turns"
    __table_args__ = (Index("ix_copilot_history", "project_id", "user_id", "created_at"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(40))
    context: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ProjectDecision(UUIDPKMixin, Base):
    """Append-only shared project notes; never a domain approval or execution authority."""

    __tablename__ = "project_decisions"
    __table_args__ = (
        Index("ix_project_decisions_history", "project_id", "created_at"),
        UniqueConstraint("supersedes_id", name="uq_project_decision_successor"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(120))
    decision: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("pi_analyses.id", ondelete="SET NULL"))
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("project_decisions.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class IdeaRevision(UUIDPKMixin, Base):
    __tablename__ = "intelligence_idea_revisions"
    __table_args__ = (UniqueConstraint("project_id", "revision", name="uq_intelligence_idea_project_revision"),)

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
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
    # Boom task that produced this artifact (Phase 3). A retried task reuses the
    # artifact its earlier attempt already committed instead of regenerating it.
    producer_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ClarificationQuestion(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "intelligence_clarification_questions"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_intelligence_question_project_key"),)

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(10), nullable=False)  # "Q-001"
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False)
    blocks_architecture: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    related_requirement_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)  # "rule" | "llm"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", index=True)
    dismissal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requirements_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    answers: Mapped[list["ClarificationAnswer"]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="ClarificationAnswer.created_at"
    )

    @property
    def latest_answer(self) -> str | None:
        answers = [a for a in self.answers if a.kind == "answer"]
        return answers[-1].answer if answers else None

    @property
    def latest_assumption(self) -> str | None:
        """The resolution recorded with the most recent dismissal, if the question is dismissed."""
        if self.status != "dismissed":
            return None
        dismissals = [a for a in self.answers if a.kind == "dismissal"]
        return dismissals[-1].answer if dismissals else None


class ClarificationAnswer(UUIDPKMixin, Base):
    __tablename__ = "intelligence_clarification_answers"

    question_id: Mapped[str] = mapped_column(
        ForeignKey("intelligence_clarification_questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # "answer" | "dismissal". Every resolution is an immutable row; their count per
    # project is the clarification revision that requirements are derived from.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="answer", server_default="answer")
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    answered_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    question: Mapped["ClarificationQuestion"] = relationship(back_populates="answers")


class SpecificationApproval(UUIDPKMixin, Base):
    """
    A decision on one exact specification snapshot (Phase 3).

    Bound to the snapshot row AND its canonical content hash, so approval of
    one version can never carry over to another; one decision per snapshot.
    """

    __tablename__ = "intelligence_specification_approvals"
    __table_args__ = (UniqueConstraint("snapshot_id", name="uq_intelligence_approval_snapshot"),)

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("intelligence_artifacts.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    canonicalization: Mapped[str] = mapped_column(String(40), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # "approved" | "rejected"
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
