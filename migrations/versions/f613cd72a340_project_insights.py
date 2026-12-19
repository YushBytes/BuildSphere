"""Version-pinned Insights captures, persistent finding identity and occurrences."""

import sqlalchemy as sa
from alembic import op

revision = "f613cd72a340"
down_revision = "e512bc61f239"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pi_insight_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id", sa.String(36), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("objective", sa.String(30), nullable=False),
        *[
            sa.Column(name, sa.JSON(), nullable=False)
            for name in ["required", "evidence", "relationships", "coverage", "lineage"]
        ],
        sa.Column("story", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for name in ["project_id", "owner_id", "version_id"]:
        op.create_index("ix_pi_insight_reviews_" + name, "pi_insight_reviews", [name])
    op.create_table(
        "pi_insight_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id", sa.String(36), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "owner_id", "fingerprint", name="uq_insight_identity"),
    )
    op.create_table(
        "pi_insight_occurrences",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "review_id", sa.String(36), sa.ForeignKey("pi_insight_reviews.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "finding_id", sa.String(36), sa.ForeignKey("pi_insight_findings.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("inference", sa.JSON()),
        sa.UniqueConstraint("review_id", "finding_id", name="uq_insight_occurrence"),
    )
    for name in ["review_id", "finding_id"]:
        op.create_index("ix_pi_insight_occurrences_" + name, "pi_insight_occurrences", [name])


def downgrade():
    op.drop_table("pi_insight_occurrences")
    op.drop_table("pi_insight_findings")
    op.drop_table("pi_insight_reviews")
