"""
Project Intelligence persistence (Phase 5, migration f7a8b9c0d1e2).

- pi_snapshots: immutable repository snapshots (one manifest hash per project).
- pi_files: the snapshot's file inventory (content lives in the blob store).
- pi_analyses: one analysis per (snapshot, analyzer version): the cache key.
- pi_nodes / pi_edges: the evidence-backed knowledge graph (Project X-Ray).
- pi_findings: technical-debt and static security signals.

Large reports are artifacts (artifact registry), not rows.
"""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class RepositorySnapshot(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "pi_snapshots"
    __table_args__ = (
        UniqueConstraint("project_id", "manifest_sha256", name="uq_pi_snapshot_manifest"),
        Index("ix_pi_snapshots_project_created", "project_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # github | archive
    repository_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    default_branch: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    archive_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    archive_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    languages: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    skipped: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # ready
    import_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class SnapshotFile(UUIDPKMixin, Base):
    __tablename__ = "pi_files"
    __table_args__ = (UniqueConstraint("snapshot_id", "path", name="uq_pi_file_path"),)

    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # None: content not stored
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    language: Mapped[str] = mapped_column(String(30), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    line_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # stored | secret_excluded | binary | too_large | undecodable
    content_status: Mapped[str] = mapped_column(String(30), nullable=False)


class ProjectAnalysis(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "pi_analyses"
    __table_args__ = (UniqueConstraint("snapshot_id", "analyzer_version", name="uq_pi_analysis_version"),)

    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    analyzer_version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # running | ready
    # step -> artifact id of that step's deterministic output
    steps: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GraphNode(Base):
    __tablename__ = "pi_nodes"
    __table_args__ = (
        Index("ix_pi_nodes_analysis_kind", "analysis_id", "kind"),
        Index("ix_pi_nodes_analysis_name", "analysis_id", "name"),
        Index("ix_pi_nodes_analysis_path", "analysis_id", "path"),
    )

    analysis_id: Mapped[str] = mapped_column(ForeignKey("pi_analyses.id", ondelete="CASCADE"), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    line_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attrs: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class GraphEdge(Base):
    __tablename__ = "pi_edges"
    __table_args__ = (
        Index("ix_pi_edges_analysis_source", "analysis_id", "source_id"),
        Index("ix_pi_edges_analysis_target", "analysis_id", "target_id"),
        Index("ix_pi_edges_analysis_kind", "analysis_id", "kind"),
    )

    analysis_id: Mapped[str] = mapped_column(ForeignKey("pi_analyses.id", ondelete="CASCADE"), primary_key=True)
    edge_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    source_id: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[str] = mapped_column(String(40), nullable=False)
    # {"path", "line", "method": "python_ast" | "manifest" | "heuristic_regex" | "derived", "support": ...}
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Finding(Base):
    __tablename__ = "pi_findings"
    __table_args__ = (Index("ix_pi_findings_analysis_severity", "analysis_id", "severity"),)

    analysis_id: Mapped[str] = mapped_column(ForeignKey("pi_analyses.id", ondelete="CASCADE"), primary_key=True)
    finding_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    rule: Mapped[str] = mapped_column(String(60), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    confidence: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class ProjectVisit(UUIDPKMixin, Base):
    """Private navigation metadata; never source content, credentials or AI prompts."""

    __tablename__ = "pi_project_visits"
    __table_args__ = (
        UniqueConstraint("user_id", "project_id", name="uq_pi_visit_user_project"),
        Index("ix_pi_visit_user_opened", "user_id", "last_opened_at"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    tool: Mapped[str] = mapped_column(String(30), nullable=False)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="SET NULL"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
