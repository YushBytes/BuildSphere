"""BuildSphere Intelligence: idea revisions, versioned artifacts, clarifications

Revision ID: 7c3d9e4a1f20
Revises: 5b8e1d2f9a40
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c3d9e4a1f20"
down_revision: Union[str, None] = "5b8e1d2f9a40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "intelligence_idea_revisions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "revision", name="uq_intelligence_idea_project_revision"),
    )
    op.create_index("ix_intelligence_idea_revisions_project_id", "intelligence_idea_revisions", ["project_id"])

    op.create_table(
        "intelligence_artifacts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.String(length=20), nullable=False),
        sa.Column("idea_revision", sa.Integer(), nullable=False),
        sa.Column("based_on", sa.JSON(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("generated_by", sa.String(length=20), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "kind", "version", name="uq_intelligence_artifact_project_kind_version"),
    )
    op.create_index("ix_intelligence_artifacts_project_kind", "intelligence_artifacts", ["project_id", "kind"])
    op.create_index("ix_intelligence_artifacts_project_created", "intelligence_artifacts", ["project_id", "created_at"])

    op.create_table(
        "intelligence_clarification_questions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(length=10), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("blocks_architecture", sa.Boolean(), nullable=False),
        sa.Column("related_requirement_ids", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("dismissal_reason", sa.Text(), nullable=True),
        sa.Column("requirements_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "key", name="uq_intelligence_question_project_key"),
    )
    op.create_index("ix_intelligence_clarification_questions_project_id", "intelligence_clarification_questions", ["project_id"])
    op.create_index("ix_intelligence_clarification_questions_status", "intelligence_clarification_questions", ["status"])

    op.create_table(
        "intelligence_clarification_answers",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("question_id", sa.String(),
                  sa.ForeignKey("intelligence_clarification_questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("answered_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_intelligence_clarification_answers_question_id", "intelligence_clarification_answers", ["question_id"])


def downgrade() -> None:
    op.drop_table("intelligence_clarification_answers")
    op.drop_table("intelligence_clarification_questions")
    op.drop_table("intelligence_artifacts")
    op.drop_table("intelligence_idea_revisions")
