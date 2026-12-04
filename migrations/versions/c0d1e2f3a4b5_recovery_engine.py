"""Recovery Engine: cases, case events, proposals, approvals, attempts, links, reports, policies; quality
plan-approval delegation columns

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
Create Date: 2026-12-05

Additive. Orchestration stays in Boom; execution in the Assembly Sandbox; verification in Quality Guardian;
patches, reports and context documents in the artifact registry.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0d1e2f3a4b5"
down_revision: str | None = "b9c0d1e2f3a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _case_fk() -> sa.Column:
    return sa.Column("case_id", sa.String(), sa.ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "recovery_cases",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(),
            sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("state", sa.String(length=30), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("quality_run_id", sa.String(length=36), nullable=True),
        sa.Column("target_finding_ids", sa.JSON(), nullable=False),
        sa.Column("target_check_ids", sa.JSON(), nullable=False),
        sa.Column("target_fingerprints", sa.JSON(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("base_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("base_revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("current_revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("policy", sa.JSON(), nullable=False),
        sa.Column("policy_version", sa.String(length=40), nullable=False),
        sa.Column("classification", sa.JSON(), nullable=False),
        sa.Column("diagnosis", sa.JSON(), nullable=False),
        sa.Column("context_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("current_proposal_id", sa.String(length=36), nullable=True),
        sa.Column("outcome", sa.String(length=30), nullable=True),
        sa.Column("failure_code", sa.String(length=60), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        sa.Column("proposals_generated", sa.Integer(), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
    )
    op.create_index("ix_recovery_cases_project_created", "recovery_cases", ["project_id", "created_at"])

    op.create_table(
        "recovery_case_events",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("from_state", sa.String(length=30), nullable=True),
        sa.Column("to_state", sa.String(length=30), nullable=False),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        _ts("created_at", False),
        sa.UniqueConstraint("case_id", "seq", name="uq_recovery_event_seq"),
    )

    op.create_table(
        "recovery_proposals",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("generated_by", sa.String(length=80), nullable=False),
        sa.Column("base_revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("expected_revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("patch", sa.JSON(), nullable=False),
        sa.Column("patch_sha256", sa.String(length=64), nullable=False),
        sa.Column("risk", sa.String(length=20), nullable=False),
        sa.Column("risk_reasons", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.JSON(), nullable=False),
        sa.Column("apply_plan", sa.JSON(), nullable=False),
        sa.Column("verification_plan", sa.JSON(), nullable=False),
        sa.Column("proposal_sha256", sa.String(length=64), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=True),
        _ts("created_at", False),
        sa.UniqueConstraint("case_id", "revision", name="uq_recovery_proposal_revision"),
    )

    op.create_table(
        "recovery_approvals",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("proposal_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("proposal_sha256", sa.String(length=64), nullable=False),
        sa.Column("acknowledged_high_risk", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        _ts("created_at", False),
        _ts("invalidated_at"),
        sa.Column("invalidation_reason", sa.String(length=300), nullable=True),
    )
    op.create_index("ix_recovery_approvals_case_id", "recovery_approvals", ["case_id"])

    op.create_table(
        "recovery_attempts",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("proposal_id", sa.String(length=36), nullable=False),
        sa.Column("approval_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("repair_workspace_id", sa.String(length=36), nullable=True),
        sa.Column("apply_job_id", sa.String(length=36), nullable=True),
        sa.Column("repaired_revision_sha256", sa.String(length=64), nullable=True),
        sa.Column("verification_quality_run_id", sa.String(length=36), nullable=True),
        sa.Column("outcome", sa.String(length=30), nullable=True),
        sa.Column("comparison", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("rollback", sa.JSON(), nullable=False),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("run_id", name="uq_recovery_attempts_run_id"),
    )
    op.create_index("ix_recovery_attempts_case_id", "recovery_attempts", ["case_id"])

    op.create_table(
        "recovery_links",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("task_key", sa.String(length=40), nullable=False),
        sa.Column("child_kind", sa.String(length=20), nullable=False),
        sa.Column("child_id", sa.String(length=36), nullable=False),
        sa.Column("child_run_id", sa.String(length=36), nullable=False),
        _ts("created_at", False),
        sa.UniqueConstraint("run_id", "task_key", name="uq_recovery_link_task"),
    )
    op.create_index("ix_recovery_links_child_run_id", "recovery_links", ["child_run_id"])

    op.create_table(
        "recovery_reports",
        sa.Column("id", sa.String(), primary_key=True),
        _case_fk(),
        sa.Column("attempt_id", sa.String(length=36), nullable=True),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        _ts("created_at", False),
    )
    op.create_index("ix_recovery_reports_case_id", "recovery_reports", ["case_id"])

    op.create_table(
        "recovery_policies",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("document_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", False),
        sa.UniqueConstraint("project_id", "version", name="uq_recovery_policy_version"),
    )

    with op.batch_alter_table("quality_runs") as batch:
        batch.add_column(sa.Column("approval_source", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("approval_delegation", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("quality_runs") as batch:
        batch.drop_column("approval_delegation")
        batch.drop_column("approval_source")
    op.drop_table("recovery_policies")
    op.drop_table("recovery_reports")
    op.drop_table("recovery_links")
    op.drop_table("recovery_attempts")
    op.drop_table("recovery_approvals")
    op.drop_table("recovery_proposals")
    op.drop_table("recovery_case_events")
    op.drop_table("recovery_cases")
