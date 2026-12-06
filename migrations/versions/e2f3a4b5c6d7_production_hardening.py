"""Production hardening: OIDC identities, login states, sessions, rate-limit windows, secret metadata and versions,
worker heartbeats

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-06

Additive. No column stores a secret value, a session token or a raw login state (hashes and references only).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2f3a4b5c6d7"
down_revision: str | None = "d1e2f3a4b5c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _stamps() -> list[sa.Column]:
    return [_ts("created_at", False), _ts("updated_at", False)]


def upgrade() -> None:
    op.create_table(
        "auth_identities",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issuer", sa.String(300), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        _ts("last_login_at"),
        *_stamps(),
        sa.UniqueConstraint("issuer", "subject", name="uq_auth_identity_issuer_subject"),
    )
    op.create_index("ix_auth_identities_user_id", "auth_identities", ["user_id"])
    op.create_table(
        "auth_login_states",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("binding_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(128), nullable=False),
        sa.Column("code_verifier", sa.String(128), nullable=False),
        sa.Column("return_to", sa.String(200), nullable=False),
        _ts("expires_at", False),
        _ts("consumed_at"),
        *_stamps(),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("identity_id", sa.String(), sa.ForeignKey("auth_identities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("method", sa.String(20), nullable=False),
        _ts("expires_at", False),
        _ts("idle_expires_at", False),
        _ts("last_seen_at", False),
        _ts("revoked_at"),
        sa.Column("revoked_reason", sa.String(40), nullable=True),
        *_stamps(),
    )
    op.create_index("ix_auth_sessions_user", "auth_sessions", ["user_id", "revoked_at"])
    op.create_table(
        "platform_rate_limits",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("window_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "platform_secrets",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column("environment_id", sa.String(36), nullable=True),
        sa.Column("scope_key", sa.String(120), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("path", sa.String(200), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        _ts("rotated_at"),
        _ts("revoked_at"),
        _ts("deleted_at"),
        _ts("last_accessed_at"),
        sa.Column("access_count", sa.Integer(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("scope_key", "name", name="uq_platform_secret_scope_name"),
    )
    op.create_index("ix_platform_secrets_organization_id", "platform_secrets", ["organization_id"])
    op.create_table(
        "platform_secret_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("secret_id", sa.String(), sa.ForeignKey("platform_secrets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        _ts("created_at", False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("secret_id", "version", name="uq_platform_secret_version"),
    )
    op.create_table(
        "platform_worker_heartbeats",
        sa.Column("worker_id", sa.String(64), primary_key=True),
        _ts("last_seen_at", False),
        _ts("started_at", False),
    )


def downgrade() -> None:
    op.drop_table("platform_worker_heartbeats")
    op.drop_table("platform_secret_versions")
    op.drop_index("ix_platform_secrets_organization_id", table_name="platform_secrets")
    op.drop_table("platform_secrets")
    op.drop_table("platform_rate_limits")
    op.drop_index("ix_auth_sessions_user", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_table("auth_login_states")
    op.drop_index("ix_auth_identities_user_id", table_name="auth_identities")
    op.drop_table("auth_identities")
