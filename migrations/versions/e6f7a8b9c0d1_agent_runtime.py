"""Agent Runtime: executions, ordered action history, operation-bound approvals

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-03

Additive. Lifecycle stays in Boom (runs, tasks, attempts, events); results
stay in the artifact registry. These tables hold only agent-level state.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e6f7a8b9c0d1"
down_revision: str | None = "d5e6f7a8b9c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "agent_executions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(),
            sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("input_sha256", sa.String(length=64), nullable=False),
        sa.Column("artifact_ids", sa.JSON(), nullable=False),
        sa.Column("snapshot_version", sa.Integer(), nullable=True),
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=True),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("completion_reason", sa.String(length=40), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("steps_used", sa.Integer(), nullable=False),
        sa.Column("result_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("started_at"),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("run_id", name="uq_agent_executions_run_id"),
    )
    op.create_index("ix_agent_executions_project_created", "agent_executions", ["project_id", "created_at"])

    op.create_table(
        "agent_actions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "execution_id", sa.String(), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("tool_ref", sa.String(length=100), nullable=True),
        sa.Column("input", sa.JSON(), nullable=True),
        sa.Column("input_sha256", sa.String(length=64), nullable=True),
        sa.Column("observation", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("execution_id", "seq", name="uq_agent_action_seq"),
    )
    op.create_index("ix_agent_actions_execution_id", "agent_actions", ["execution_id"])

    op.create_table(
        "agent_approvals",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "execution_id", sa.String(), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("action_id", sa.String(), sa.ForeignKey("agent_actions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("tool_ref", sa.String(length=100), nullable=False),
        sa.Column("operation_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        _ts("requested_at", False),
        _ts("expires_at", False),
        sa.Column("decided_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("decided_at"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.UniqueConstraint("action_id", name="uq_agent_approval_action"),
    )
    op.create_index("ix_agent_approvals_execution_id", "agent_approvals", ["execution_id"])
    op.create_index("ix_agent_approvals_project_status", "agent_approvals", ["project_id", "status"])


def downgrade() -> None:
    op.drop_table("agent_approvals")
    op.drop_table("agent_actions")
    op.drop_table("agent_executions")
