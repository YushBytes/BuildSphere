"""Private, bounded project navigation context for the V3 workspace."""

import sqlalchemy as sa
from alembic import op

revision = "a23456789bcd"
down_revision = "a123456789bc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pi_project_visits",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool", sa.String(30), nullable=False),
        sa.Column("version_id", sa.String(), sa.ForeignKey("pi_snapshots.id", ondelete="SET NULL")),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "project_id", name="uq_pi_visit_user_project"),
    )
    op.create_index("ix_pi_visit_user_opened", "pi_project_visits", ["user_id", "last_opened_at"])


def downgrade() -> None:
    op.drop_table("pi_project_visits")
