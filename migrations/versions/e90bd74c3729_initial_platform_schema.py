"""initial platform schema

Revision ID: e90bd74c3729
Revises:
Create Date: 2026-09-05 11:24:59.421231

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e90bd74c3729'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_users",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.Enum("active", "invited", "disabled", name="user_status"), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=True),
        sa.Column("oauth_provider", sa.String(length=50), nullable=True),
        sa.Column("oauth_subject", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_users_email", "platform_users", ["email"], unique=True)

    op.create_table(
        "platform_organizations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_organizations_slug", "platform_organizations", ["slug"], unique=True)

    op.create_table(
        "platform_organization_memberships",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36),
                  sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36),
                  sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Enum("owner", "admin", "member", name="membership_role"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
    )
    op.create_index("ix_platform_organization_memberships_organization_id",
                     "platform_organization_memberships", ["organization_id"])
    op.create_index("ix_platform_organization_memberships_user_id",
                     "platform_organization_memberships", ["user_id"])

    op.create_table(
        "platform_projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36),
                  sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.Enum("draft", "building", "ready", "failed", "deployed", name="project_status"),
                  nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "slug", name="uq_project_org_slug"),
    )
    op.create_index("ix_platform_projects_organization_id", "platform_projects", ["organization_id"])
    op.create_index("ix_platform_projects_slug", "platform_projects", ["slug"])

    op.create_table(
        "platform_plugins",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("status", sa.Enum("active", "deprecated", name="plugin_status"), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_plugins_slug", "platform_plugins", ["slug"], unique=True)

    op.create_table(
        "platform_project_plugins",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36),
                  sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plugin_id", sa.String(length=36),
                  sa.ForeignKey("platform_plugins.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("status", sa.Enum("enabled", "disabled", name="project_plugin_status"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "plugin_id", name="uq_project_plugin"),
    )
    op.create_index("ix_platform_project_plugins_project_id", "platform_project_plugins", ["project_id"])
    op.create_index("ix_platform_project_plugins_plugin_id", "platform_project_plugins", ["plugin_id"])

    op.create_table(
        "platform_credentials",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36),
                  sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36),
                  sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("credential_type", sa.Enum(
            "api_key", "oauth_token", "webhook_secret", "other", name="credential_type"), nullable=False),
        sa.Column("secret_ref", sa.String(length=500), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "project_id", "provider", "credential_type",
                             name="uq_credential_scope_provider_type"),
    )
    op.create_index("ix_platform_credentials_organization_id", "platform_credentials", ["organization_id"])
    op.create_index("ix_platform_credentials_project_id", "platform_credentials", ["project_id"])

    op.create_table(
        "platform_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36),
                  sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("status", sa.Enum("queued", "running", "succeeded", "failed", "cancelled", name="job_status"),
                  nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=2000), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_jobs_project_id", "platform_jobs", ["project_id"])
    op.create_index("ix_platform_jobs_type", "platform_jobs", ["type"])
    op.create_index("ix_platform_jobs_status", "platform_jobs", ["status"])

    op.create_table(
        "platform_audit_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36),
                  sa.ForeignKey("platform_organizations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", sa.String(length=36),
                  sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("project_id", sa.String(length=36),
                  sa.ForeignKey("platform_projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=100), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_audit_logs_organization_id", "platform_audit_logs", ["organization_id"])
    op.create_index("ix_platform_audit_logs_user_id", "platform_audit_logs", ["user_id"])
    op.create_index("ix_platform_audit_logs_project_id", "platform_audit_logs", ["project_id"])
    op.create_index("ix_platform_audit_logs_action", "platform_audit_logs", ["action"])


def downgrade() -> None:
    op.drop_table("platform_audit_logs")
    op.drop_table("platform_jobs")
    op.drop_table("platform_credentials")
    op.drop_table("platform_project_plugins")
    op.drop_table("platform_plugins")
    op.drop_table("platform_projects")
    op.drop_table("platform_organization_memberships")
    op.drop_table("platform_organizations")
    op.drop_table("platform_users")

    # Explicitly drop the named enum types (Postgres leaves them behind
    # after drop_table since they're not owned by any one table).
    bind = op.get_bind()
    for enum_name in (
        "user_status", "membership_role", "project_status", "plugin_status",
        "project_plugin_status", "credential_type", "job_status",
    ):
        sa.Enum(name=enum_name).drop(bind, checkfirst=True)
