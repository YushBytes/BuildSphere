"""BuildSphere Bench: versioned suites and tasks, pinned runs, insert-only results

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-12-06

Additive.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a4b5c6d7e8"
down_revision: str | None = "e2f3a4b5c6d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "bench_suites",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("dataset_version", sa.String(20), nullable=False),
        sa.Column("dataset_ref", sa.String(200), nullable=False),
        sa.Column("dataset_sha256", sa.String(64), nullable=False),
        sa.Column("evaluator_version", sa.String(40), nullable=False),
        sa.Column("scoring", sa.JSON(), nullable=False),
        sa.Column("scoring_sha256", sa.String(64), nullable=False),
        sa.Column("task_count", sa.Integer(), nullable=False),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("key", "version", name="uq_bench_suite_version"),
    )
    op.create_table(
        "bench_tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("suite_id", sa.String(), sa.ForeignKey("bench_suites.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("difficulty", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("evaluation_method", sa.String(20), nullable=False),
        sa.Column("control", sa.String(20), nullable=True),
        sa.Column("scripted_only", sa.Boolean(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("dataset_version", sa.String(20), nullable=False),
        sa.UniqueConstraint("suite_id", "key", name="uq_bench_task_key"),
    )
    op.create_table(
        "bench_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("suite_id", sa.String(), sa.ForeignKey("bench_suites.id"), nullable=False),
        sa.Column("suite_key", sa.String(60), nullable=False),
        sa.Column("suite_version", sa.String(20), nullable=False),
        sa.Column("dataset_sha256", sa.String(64), nullable=False),
        sa.Column("evaluator_version", sa.String(40), nullable=False),
        sa.Column("scoring_sha256", sa.String(64), nullable=False),
        sa.Column("task_set_sha256", sa.String(64), nullable=False),
        sa.Column("buildsphere_commit", sa.String(64), nullable=False),
        sa.Column("provider_mode", sa.String(20), nullable=False),
        sa.Column("provider_config", sa.JSON(), nullable=False),
        sa.Column("execution_config", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(120), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("boom_run_id", sa.String(36), nullable=True),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        _ts("started_at"),
        _ts("completed_at"),
        sa.Column("totals", sa.JSON(), nullable=False),
        sa.Column("report_artifact_id", sa.String(36), nullable=True),
        sa.Column("report_sha256", sa.String(64), nullable=True),
        sa.Column("failure_code", sa.String(60), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at", False),
        _ts("updated_at", False),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_bench_run_idempotency"),
    )
    op.create_index("ix_bench_runs_project_created", "bench_runs", ["project_id", "created_at"])
    op.create_table(
        "bench_results",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("bench_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(), sa.ForeignKey("bench_tasks.id"), nullable=True),
        sa.Column("task_key", sa.String(100), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("failed_assertions", sa.JSON(), nullable=False),
        sa.Column("failure_category", sa.String(60), nullable=True),
        sa.Column("task_content_sha256", sa.String(64), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.BigInteger(), nullable=False),
        sa.Column("provider_attempts", sa.Integer(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=True),
        sa.Column("provider", sa.String(60), nullable=True),
        _ts("created_at", False),
        sa.UniqueConstraint("run_id", "task_key", name="uq_bench_result_task"),
    )


def downgrade() -> None:
    op.drop_table("bench_results")
    op.drop_index("ix_bench_runs_project_created", table_name="bench_runs")
    op.drop_table("bench_runs")
    op.drop_table("bench_tasks")
    op.drop_table("bench_suites")
