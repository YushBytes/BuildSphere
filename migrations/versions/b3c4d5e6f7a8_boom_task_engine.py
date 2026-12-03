"""Boom task engine: workflow runs, tasks, dependencies, attempts, ordered events

Revision ID: b3c4d5e6f7a8
Revises: 9b2e5d7c3a10
Create Date: 2026-12-03

Additive. The legacy boom_runs / boom_stages / boom_events tables are kept
unchanged as read-only history; no backfill is needed because legacy runs
are not executed by the new engine.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3c4d5e6f7a8"
down_revision: str | None = "9b2e5d7c3a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "boom_workflow_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            sa.String(),
            sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workflow_type", sa.String(length=80), nullable=False),
        sa.Column("workflow_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("spec_snapshot_id", sa.String(length=36), nullable=True),
        sa.Column("spec_snapshot_version", sa.Integer(), nullable=True),
        sa.Column("spec_snapshot_sha256", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("request_sha256", sa.String(length=64), nullable=True),
        sa.Column("event_seq", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("cancel_requested_at"),
        _ts("started_at"),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_boom_workflow_run_idempotency"),
    )
    op.create_index("ix_boom_workflow_runs_status", "boom_workflow_runs", ["status"])
    op.create_index("ix_boom_workflow_runs_project_created", "boom_workflow_runs", ["project_id", "created_at"])

    op.create_table(
        "boom_tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("task_type", sa.String(length=80), nullable=False),
        sa.Column("task_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("attempt_budget", sa.Integer(), nullable=False),
        sa.Column("attempt_timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("total_timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("retry_base_seconds", sa.Float(), nullable=False),
        sa.Column("retry_cap_seconds", sa.Float(), nullable=False),
        _ts("deadline_at"),
        _ts("next_attempt_at"),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        _ts("lease_expires_at"),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        _ts("cancel_requested_at"),
        _ts("started_at"),
        _ts("completed_at"),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("run_id", "key", name="uq_boom_task_run_key"),
    )
    op.create_index("ix_boom_tasks_run_id", "boom_tasks", ["run_id"])
    op.create_index("ix_boom_tasks_project_id", "boom_tasks", ["project_id"])
    op.create_index("ix_boom_tasks_claimable", "boom_tasks", ["status", "next_attempt_at"])
    op.create_index("ix_boom_tasks_lease", "boom_tasks", ["status", "lease_expires_at"])

    op.create_table(
        "boom_task_dependencies",
        sa.Column("task_id", sa.String(), sa.ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("depends_on_id", sa.String(), sa.ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("condition", sa.String(length=20), nullable=False),
        sa.PrimaryKeyConstraint("task_id", "depends_on_id", name="pk_boom_task_dependencies"),
    )

    op.create_table(
        "boom_task_attempts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("task_id", sa.String(), sa.ForeignKey("boom_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        _ts("started_at", False),
        _ts("finished_at"),
        sa.UniqueConstraint("task_id", "attempt_number", name="uq_boom_task_attempt_number"),
    )
    op.create_index("ix_boom_task_attempts_task_id", "boom_task_attempts", ["task_id"])

    op.create_table(
        "boom_workflow_events",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        _ts("created_at", False),
        sa.UniqueConstraint("run_id", "seq", name="uq_boom_workflow_event_seq"),
    )


def downgrade() -> None:
    op.drop_table("boom_workflow_events")
    op.drop_table("boom_task_attempts")
    op.drop_table("boom_task_dependencies")
    op.drop_table("boom_tasks")
    op.drop_table("boom_workflow_runs")
