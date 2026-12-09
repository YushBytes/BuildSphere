"""Append-only project engineering decision journal."""

import sqlalchemy as sa
from alembic import op

revision = "a123456789bc"
down_revision = "a0123456789b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_decisions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("analysis_id", sa.String(), sa.ForeignKey("pi_analyses.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "supersedes_id", sa.String(), sa.ForeignKey("project_decisions.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("supersedes_id", name="uq_project_decision_successor"),
    )
    op.create_index("ix_project_decisions_history", "project_decisions", ["project_id", "created_at"])


def downgrade() -> None:
    op.drop_table("project_decisions")
