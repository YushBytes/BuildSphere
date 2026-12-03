"""
Artifact and evidence registry (Phase 3).

Metadata lives in the database; content lives in a content-addressed blob
store (never unbounded DB blobs). Every record carries its SHA-256 and size,
and reads re-verify both.
"""

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class Artifact(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        UniqueConstraint("project_id", "name", "version", name="uq_artifact_project_name_version"),
        # At-least-once tasks: one record per (task, name); NULL task ids do not collide.
        UniqueConstraint("task_id", "name", name="uq_artifact_task_name"),
        Index("ix_artifacts_project_created", "project_id", "created_at"),
        Index("ix_artifacts_run_id", "run_id"),
        Index("ix_artifacts_sha256", "sha256"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attempt_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # e.g. engineering_plan, specification_snapshot, evidence
    artifact_type: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(20), nullable=False)
    storage_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    # Small, non-secret descriptive metadata (bounded at write time).
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
