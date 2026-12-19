"""Owner-scoped backend testing experiments."""

import sqlalchemy as sa
from alembic import op

revision = "e512bc61f239"
down_revision = "d411ab50e128"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pi_backend_testing_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("goal", sa.String(400), nullable=False),
        sa.Column("target", sa.JSON(), nullable=False),
        sa.Column("discovery", sa.JSON(), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("plan_hash", sa.String(64), nullable=False),
        sa.Column("proposal", sa.JSON()),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("interpretation", sa.JSON()),
        sa.Column("comparison", sa.JSON()),
        sa.Column("baseline_id", sa.String(36)),
        sa.Column("repeats", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(240)),
        sa.Column("slot", sa.Integer(), unique=True),
        sa.Column("active_project", sa.String(36), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pi_backend_testing_runs_project_id", "pi_backend_testing_runs", ["project_id"])


def downgrade():
    op.drop_table("pi_backend_testing_runs")
