"""
Authentication state (Phase 12, ADR-019).

- `AuthIdentity` links a verified external identity (issuer, subject) to a platform user. Identities are never
  linked by e-mail address alone.
- `AuthLoginState` is one pending OIDC login: single use, short-lived, bound to the browser that started it
  (only hashes of the state and the browser binding are stored).
- `AuthSession` is a server-side session. Only the SHA-256 of the session token is stored, so a database
  read does not yield usable sessions. Sessions have an absolute and an idle expiry and can be revoked.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class AuthIdentity(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "auth_identities"
    __table_args__ = (UniqueConstraint("issuer", "subject", name="uq_auth_identity_issuer_subject"),)

    user_id: Mapped[str] = mapped_column(
        ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    issuer: Mapped[str] = mapped_column(String(300), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)  # informational snapshot, never a key
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthLoginState(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "auth_login_states"

    state_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    binding_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    # PKCE verifier: needed at the callback; useless without the authorization code; deleted on use.
    code_verifier: Mapped[str] = mapped_column(String(128), nullable=False)
    return_to: Mapped[str] = mapped_column(String(200), nullable=False, default="/")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthSession(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (Index("ix_auth_sessions_user", "user_id", "revoked_at"),)

    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False)
    identity_id: Mapped[str | None] = mapped_column(
        ForeignKey("auth_identities.id", ondelete="SET NULL"), nullable=True
    )
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # oidc
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
