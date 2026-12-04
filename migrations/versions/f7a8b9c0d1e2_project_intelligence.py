"""Project Intelligence: snapshots, file inventory, analyses, knowledge graph, findings

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-04

Additive. Reports and file contents live in the artifact registry and the
content-addressed blob store, not in these tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7a8b9c0d1e2"
down_revision: str | None = "e6f7a8b9c0d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "pi_snapshots",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(),
            sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_type", sa.String(length=20), nullable=False),
        sa.Column("repository_url", sa.String(length=300), nullable=True),
        sa.Column("default_branch", sa.String(length=200), nullable=True),
        sa.Column("ref", sa.String(length=200), nullable=True),
        sa.Column("commit_sha", sa.String(length=40), nullable=True),
        sa.Column("archive_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("archive_sha256", sa.String(length=64), nullable=True),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("manifest_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column("languages", sa.JSON(), nullable=False),
        sa.Column("skipped", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("import_run_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("project_id", "manifest_sha256", name="uq_pi_snapshot_manifest"),
    )
    op.create_index("ix_pi_snapshots_project_created", "pi_snapshots", ["project_id", "created_at"])

    op.create_table(
        "pi_files",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("language", sa.String(length=30), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=True),
        sa.Column("content_status", sa.String(length=30), nullable=False),
        sa.UniqueConstraint("snapshot_id", "path", name="uq_pi_file_path"),
    )
    op.create_index("ix_pi_files_snapshot_id", "pi_files", ["snapshot_id"])

    op.create_table(
        "pi_analyses",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("analyzer_version", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("snapshot_id", "analyzer_version", name="uq_pi_analysis_version"),
    )
    op.create_index("ix_pi_analyses_snapshot_id", "pi_analyses", ["snapshot_id"])
    op.create_index("ix_pi_analyses_project_id", "pi_analyses", ["project_id"])

    op.create_table(
        "pi_nodes",
        sa.Column("analysis_id", sa.String(), sa.ForeignKey("pi_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_id", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=True),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("attrs", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("analysis_id", "node_id"),
    )
    op.create_index("ix_pi_nodes_analysis_kind", "pi_nodes", ["analysis_id", "kind"])
    op.create_index("ix_pi_nodes_analysis_name", "pi_nodes", ["analysis_id", "name"])
    op.create_index("ix_pi_nodes_analysis_path", "pi_nodes", ["analysis_id", "path"])

    op.create_table(
        "pi_edges",
        sa.Column("analysis_id", sa.String(), sa.ForeignKey("pi_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("edge_id", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("source_id", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.String(length=40), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("analysis_id", "edge_id"),
    )
    op.create_index("ix_pi_edges_analysis_source", "pi_edges", ["analysis_id", "source_id"])
    op.create_index("ix_pi_edges_analysis_target", "pi_edges", ["analysis_id", "target_id"])
    op.create_index("ix_pi_edges_analysis_kind", "pi_edges", ["analysis_id", "kind"])

    op.create_table(
        "pi_findings",
        sa.Column("analysis_id", sa.String(), sa.ForeignKey("pi_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=40), nullable=False),
        sa.Column("rule", sa.String(length=60), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("confidence", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("recommendation", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("analysis_id", "finding_id"),
    )
    op.create_index("ix_pi_findings_analysis_severity", "pi_findings", ["analysis_id", "severity"])


def downgrade() -> None:
    op.drop_table("pi_findings")
    op.drop_table("pi_edges")
    op.drop_table("pi_nodes")
    op.drop_table("pi_analyses")
    op.drop_table("pi_files")
    op.drop_table("pi_snapshots")
