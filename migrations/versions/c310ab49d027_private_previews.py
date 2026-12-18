"""Bounded immutable-source private previews."""

import sqlalchemy as sa
from alembic import op

revision = "c310ab49d027"
down_revision = "a23456789bcd"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pi_preview_sessions",
        sa.Column(
            "project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("version_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=False, unique=True),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("stack", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(240)),
        sa.Column("slot", sa.Integer(), unique=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("health_status", sa.Integer()),
    )


def downgrade():
    op.drop_table("pi_preview_sessions")
