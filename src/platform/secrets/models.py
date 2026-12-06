"""
Secret metadata (Phase 12, ADR-020). These rows hold references and lifecycle state, NEVER values.

`scope_key` = "<organization>/<project or *>/<environment or *>" so a secret name is unique per scope.
A secret is resolved only by code acting in exactly its organization, project and (if set) environment, only
while it is `active`, and only at its current version. Revoked and deleted secrets can never be resolved again.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin

SECRET_PURPOSES = ("repository", "deployment", "provider", "other")
SECRET_STATES = ("active", "revoked", "deleted")


class PlatformSecret(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "platform_secrets"
    __table_args__ = (UniqueConstraint("scope_key", "name", name="uq_platform_secret_scope_name"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=True
    )
    environment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scope_key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    path: Mapped[str] = mapped_column(String(200), nullable=False)  # provider-side key, never a value
    current_version: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PlatformSecretVersion(UUIDPKMixin, Base):
    __tablename__ = "platform_secret_versions"
    __table_args__ = (UniqueConstraint("secret_id", "version", name="uq_platform_secret_version"),)

    secret_id: Mapped[str] = mapped_column(ForeignKey("platform_secrets.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)  # the provider's version number
    state: Mapped[str] = mapped_column(String(20), nullable=False)  # current | superseded | revoked
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
