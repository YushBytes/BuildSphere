"""Durable project erasure receipts and project access fence."""

import sqlalchemy as sa
from alembic import op

revision = "b715d6703f8e"
down_revision = "a614c56f267d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_project_erasures",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("target_project_id", sa.String(36), unique=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.String(),
            sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("requested_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL")),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("platform_project_erasures")
