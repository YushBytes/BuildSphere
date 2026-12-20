"""Version-pinned insight captures and persistent, owner-scoped finding identity."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base


class InsightReview(Base):
    __tablename__ = "pi_insight_reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="CASCADE"), index=True)
    objective: Mapped[str] = mapped_column(String(30))
    required: Mapped[list] = mapped_column(JSON)
    evidence: Mapped[list] = mapped_column(JSON)
    relationships: Mapped[list] = mapped_column(JSON)
    coverage: Mapped[dict] = mapped_column(JSON)
    lineage: Mapped[dict] = mapped_column(JSON)
    story: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InsightFinding(Base):
    __tablename__ = "pi_insight_findings"
    __table_args__ = (UniqueConstraint("project_id", "owner_id", "fingerprint", name="uq_insight_identity"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"))
    owner_id: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InsightOccurrence(Base):
    __tablename__ = "pi_insight_occurrences"
    __table_args__ = (UniqueConstraint("review_id", "finding_id", name="uq_insight_occurrence"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    review_id: Mapped[str] = mapped_column(ForeignKey("pi_insight_reviews.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str] = mapped_column(ForeignKey("pi_insight_findings.id", ondelete="CASCADE"), index=True)
    document: Mapped[dict] = mapped_column(JSON)
    inference: Mapped[dict | None] = mapped_column(JSON)


class InsightLimitation(Base):
    __tablename__ = "pi_insight_limitations"
    finding_id: Mapped[str] = mapped_column(ForeignKey("pi_insight_findings.id", ondelete="CASCADE"), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="CASCADE"), primary_key=True)
    reason: Mapped[str] = mapped_column(String(400))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
