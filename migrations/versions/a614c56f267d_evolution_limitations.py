"""Persist version-scoped finding limitation decisions."""

import sqlalchemy as sa
from alembic import op

revision = "a614c56f267d"
down_revision = "f613cd72a340"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pi_insight_limitations",
        sa.Column(
            "finding_id", sa.String(36), sa.ForeignKey("pi_insight_findings.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("reason", sa.String(400), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("pi_insight_limitations")
