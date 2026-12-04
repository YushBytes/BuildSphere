"""Quality Guardian: runs, checks, findings, finding states, evidence, gate decisions, reports, policies

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-04

Additive. Orchestration stays in Boom; execution evidence comes from Assembly
Sandbox jobs; reports and evidence content live in the artifact registry.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9c0d1e2f3a4"
down_revision: str | None = "a8b9c0d1e2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _user(name: str) -> sa.Column:
    return sa.Column(name, sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "quality_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("profile_id", sa.String(length=30), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("resolved_profile", sa.JSON(), nullable=False),
        sa.Column("guardian_version", sa.String(length=20), nullable=False),
        sa.Column("input_kind", sa.String(length=20), nullable=False),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_workspace_id", sa.String(length=36), nullable=True),
        sa.Column("verification_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("revision_sha256", sa.String(length=64), nullable=False),
        sa.Column("input_identity", sa.JSON(), nullable=False),
        sa.Column("commit_sha", sa.String(length=40), nullable=True),
        sa.Column("baseline_run_id", sa.String(length=36), nullable=True),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("plan_sha256", sa.String(length=64), nullable=True),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("approval_reasons", sa.JSON(), nullable=False),
        sa.Column("approved_plan_sha256", sa.String(length=64), nullable=True),
        _user("approved_by"),
        _ts("approved_at"),
        sa.Column("gate_outcome", sa.String(length=20), nullable=True),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("resources", sa.JSON(), nullable=False),
        sa.Column("failure_code", sa.String(length=60), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        _user("created_by"),
        _ts("started_at"), _ts("completed_at"),
        _ts("created_at", False), _ts("updated_at", False),
        sa.UniqueConstraint("run_id", name="uq_quality_runs_run_id"),
    )
    op.create_index("ix_quality_runs_project_created", "quality_runs", ["project_id", "created_at"])

    op.create_table(
        "quality_checks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quality_run_id", sa.String(), sa.ForeignKey("quality_runs.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("check_id", sa.String(length=40), nullable=False),
        sa.Column("family", sa.String(length=30), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason_code", sa.String(length=60), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("analyzer_version", sa.String(length=20), nullable=False),
        sa.Column("tool", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("sandbox_job_id", sa.String(length=36), nullable=True),
        sa.Column("sandbox_run_id", sa.String(length=36), nullable=True),
        _ts("started_at"), _ts("completed_at"),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        _ts("created_at", False), _ts("updated_at", False),
        sa.UniqueConstraint("quality_run_id", "check_id", name="uq_quality_check_run_check"),
    )
    op.create_index("ix_quality_checks_quality_run_id", "quality_checks", ["quality_run_id"])
    op.create_index("ix_quality_checks_sandbox_run_id", "quality_checks", ["sandbox_run_id"])

    op.create_table(
        "quality_findings",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quality_run_id", sa.String(), sa.ForeignKey("quality_runs.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("check_id", sa.String(length=40), nullable=False),
        sa.Column("fingerprint", sa.String(length=24), nullable=False),
        sa.Column("rule", sa.String(length=80), nullable=False),
        sa.Column("rule_version", sa.String(length=20), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("confidence", sa.String(length=10), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=True),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("recommendation", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("revision_sha256", sa.String(length=64), nullable=False),
        _ts("first_seen_at", False), _ts("last_seen_at", False), _ts("created_at", False),
        sa.UniqueConstraint("quality_run_id", "fingerprint", name="uq_quality_finding_run_fp"),
    )
    op.create_index("ix_quality_findings_project_fp", "quality_findings", ["project_id", "fingerprint"])
    op.create_index("ix_quality_findings_run_severity", "quality_findings", ["quality_run_id", "severity"])

    op.create_table(
        "quality_finding_states",
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("fingerprint", sa.String(length=24), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("check_id", sa.String(length=40), nullable=False),
        sa.Column("rule", sa.String(length=80), nullable=False),
        sa.Column("first_seen_run_id", sa.String(length=36), nullable=False),
        _ts("first_seen_at", False),
        sa.Column("last_seen_run_id", sa.String(length=36), nullable=False),
        _ts("last_seen_at", False),
        sa.Column("suppression", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        _user("decided_by"),
        _ts("decided_at"), _ts("expires_at"),
        sa.PrimaryKeyConstraint("project_id", "fingerprint"),
    )

    op.create_table(
        "quality_evidence",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quality_run_id", sa.String(), sa.ForeignKey("quality_runs.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("check_id", sa.String(length=40), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        _ts("created_at", False),
    )
    op.create_index("ix_quality_evidence_quality_run_id", "quality_evidence", ["quality_run_id"])

    op.create_table(
        "quality_gate_decisions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quality_run_id", sa.String(), sa.ForeignKey("quality_runs.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("policy_version", sa.String(length=20), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("decision", sa.JSON(), nullable=False),
        _user("decided_by"),
        _ts("created_at", False),
    )
    op.create_index("ix_quality_gate_decisions_quality_run_id", "quality_gate_decisions", ["quality_run_id"])

    op.create_table(
        "quality_reports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quality_run_id", sa.String(), sa.ForeignKey("quality_runs.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("gate_decision_id", sa.String(length=36), nullable=True),
        _ts("created_at", False),
    )
    op.create_index("ix_quality_reports_quality_run_id", "quality_reports", ["quality_run_id"])

    op.create_table(
        "quality_policies",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("document_sha256", sa.String(length=64), nullable=False),
        _user("created_by"),
        _ts("created_at", False),
        sa.UniqueConstraint("project_id", "kind", "version", name="uq_quality_policy_version"),
    )


def downgrade() -> None:
    op.drop_table("quality_policies")
    op.drop_table("quality_reports")
    op.drop_table("quality_gate_decisions")
    op.drop_table("quality_evidence")
    op.drop_table("quality_finding_states")
    op.drop_table("quality_findings")
    op.drop_table("quality_checks")
    op.drop_table("quality_runs")
