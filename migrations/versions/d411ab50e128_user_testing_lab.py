"""Owner-scoped AI user testing sessions."""

import sqlalchemy as sa
from alembic import op

revision = "d411ab50e128"
down_revision = "c310ab49d027"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pi_user_testing_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("goal", sa.String(400), nullable=False),
        sa.Column("target", sa.JSON(), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("plan_hash", sa.String(64), nullable=False),
        sa.Column("proposal", sa.JSON()),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("interpretation", sa.JSON()),
        sa.Column("reason", sa.String(240)),
        sa.Column("slot", sa.Integer(), unique=True),
        sa.Column("active_project", sa.String(36), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pi_user_testing_sessions_project_id", "pi_user_testing_sessions", ["project_id"])


def downgrade():
    op.drop_table("pi_user_testing_sessions")
