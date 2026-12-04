"""Assembly Sandbox: workspaces, workspace files, sandbox jobs, concurrency slots

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-04

Additive. Lifecycle orchestration stays in Boom; outputs live in the artifact
registry; file contents in the content-addressed blob store.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8b9c0d1e2f3"
down_revision: str | None = "f7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "sandbox_workspaces",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        _ts("expires_at", False), _ts("cleaned_at"),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", False), _ts("updated_at", False),
    )
    op.create_index("ix_sandbox_workspaces_project_created", "sandbox_workspaces", ["project_id", "created_at"])

    op.create_table(
        "sandbox_workspace_files",
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("sandbox_workspaces.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("workspace_id", "path"),
    )

    op.create_table(
        "sandbox_jobs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("sandbox_workspaces.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("spec", sa.JSON(), nullable=False),
        sa.Column("spec_sha256", sa.String(length=64), nullable=False),
        sa.Column("workspace_revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("image_ref", sa.String(length=300), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("approval_reasons", sa.JSON(), nullable=False),
        sa.Column("approved_spec_sha256", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("approved_at"),
        sa.Column("approval_source", sa.String(length=80), nullable=True),
        sa.Column("backend", sa.String(length=30), nullable=True),
        sa.Column("backend_version", sa.String(length=100), nullable=True),
        sa.Column("runtime_profile", sa.String(length=20), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("failure_code", sa.String(length=60), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _ts("started_at"), _ts("completed_at"),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("resources", sa.JSON(), nullable=False),
        sa.Column("result_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("stdout_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("stderr_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("output_artifact_ids", sa.JSON(), nullable=False),
        sa.Column("collection", sa.JSON(), nullable=False),
        sa.Column("cleanup_status", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", False), _ts("updated_at", False),
        sa.UniqueConstraint("run_id", name="uq_sandbox_jobs_run_id"),
    )
    op.create_index("ix_sandbox_jobs_project_created", "sandbox_jobs", ["project_id", "created_at"])
    op.create_index("ix_sandbox_jobs_status", "sandbox_jobs", ["status"])

    op.create_table(
        "sandbox_slots",
        sa.Column("scope_type", sa.String(length=20), nullable=False),
        sa.Column("scope_id", sa.String(length=36), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        _ts("acquired_at", False),
        sa.PrimaryKeyConstraint("scope_type", "scope_id", "slot"),
    )
    op.create_index("ix_sandbox_slots_job_id", "sandbox_slots", ["job_id"])


def downgrade() -> None:
    op.drop_table("sandbox_slots")
    op.drop_table("sandbox_jobs")
    op.drop_table("sandbox_workspace_files")
    op.drop_table("sandbox_workspaces")
