"""boom orchestration engine (Phase 2)

Revision ID: c4f2a8d91b3e
Revises: e90bd74c3729
Create Date: 2026-09-11 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f2a8d91b3e'
down_revision: Union[str, None] = 'e90bd74c3729'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "boom_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36),
                  sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.String(length=36),
                  sa.ForeignKey("platform_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Enum(
            "pending", "planning", "assembling", "building", "validating",
            "healing", "deploying", "done", "failed", "cancelled",
            name="boom_run_status",
        ), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=True),
        sa.Column("plan_version", sa.String(length=20), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=2000), nullable=True),
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_wake_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_boom_run_project_idempotency_key"),
        sa.UniqueConstraint("job_id", name="uq_boom_run_job_id"),
    )
    op.create_index("ix_boom_runs_project_id", "boom_runs", ["project_id"])
    op.create_index("ix_boom_runs_status", "boom_runs", ["status"])
    op.create_index("ix_boom_runs_next_wake_at", "boom_runs", ["next_wake_at"])

    op.create_table(
        "boom_stages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("run_id", sa.String(length=36),
                  sa.ForeignKey("boom_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Enum("intent", "figma", "generate", "validate", name="boom_stage_name"),
                  nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum(
            "pending", "running", "succeeded", "failed", "skipped", "cancelled", name="boom_stage_status",
        ), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=2000), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "name", name="uq_boom_stage_run_name"),
    )
    op.create_index("ix_boom_stages_run_id", "boom_stages", ["run_id"])
    op.create_index("ix_boom_stages_status", "boom_stages", ["status"])

    op.create_table(
        "boom_events",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36),
                  sa.ForeignKey("boom_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_id", sa.String(length=36),
                  sa.ForeignKey("boom_stages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_boom_events_id", "boom_events", ["id"], unique=True)
    op.create_index("ix_boom_events_run_id", "boom_events", ["run_id"])
    op.create_index("ix_boom_events_stage_id", "boom_events", ["stage_id"])
    op.create_index("ix_boom_events_event_type", "boom_events", ["event_type"])
    op.create_index("ix_boom_events_created_at", "boom_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("boom_events")
    op.drop_table("boom_stages")
    op.drop_table("boom_runs")

    bind = op.get_bind()
    for enum_name in ("boom_stage_status", "boom_stage_name", "boom_run_status"):
        sa.Enum(name=enum_name).drop(bind, checkfirst=True)
