"""Intelligence trust: clarification resolution kinds, producer task ids, specification approvals

Revision ID: 9b2e5d7c3a10
Revises: 7c3d9e4a1f20
Create Date: 2026-12-03

Additive only. Existing clarification answers become kind="answer" (they all
were answers). Existing artifacts get producer_task_id = NULL.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b2e5d7c3a10"
down_revision: str | None = "7c3d9e4a1f20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("intelligence_clarification_answers") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=20), nullable=False, server_default="answer"))
    with op.batch_alter_table("intelligence_artifacts") as batch:
        batch.add_column(sa.Column("producer_task_id", sa.String(length=36), nullable=True))
        batch.create_index("ix_intelligence_artifacts_producer_task_id", ["producer_task_id"])

    op.create_table(
        "intelligence_specification_approvals",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_id", sa.String(), sa.ForeignKey("intelligence_artifacts.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("snapshot_version", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("canonicalization", sa.String(length=40), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("snapshot_id", name="uq_intelligence_approval_snapshot"),
    )
    op.create_index("ix_intelligence_specification_approvals_project_id",
                    "intelligence_specification_approvals", ["project_id"])


def downgrade() -> None:
    op.drop_table("intelligence_specification_approvals")
    with op.batch_alter_table("intelligence_artifacts") as batch:
        batch.drop_index("ix_intelligence_artifacts_producer_task_id")
        batch.drop_column("producer_task_id")
    with op.batch_alter_table("intelligence_clarification_answers") as batch:
        batch.drop_column("kind")
