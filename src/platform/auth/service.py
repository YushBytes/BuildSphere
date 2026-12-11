"""
OIDC login and server-side sessions (Phase 12, ADR-019).

Flow (the Next.js server is the only caller; it holds the service API key):

1. `start_login(binding)`: the web server generates a random browser binding, keeps it in an httpOnly cookie,
   and sends it here. A login state (hashes of state and binding, nonce, PKCE verifier, expiry) is stored and
   the provider's authorization URL is returned.
2. `complete_login(code, state, binding)`: the state must exist, be unexpired, unconsumed and bound to the same
   browser. It is consumed first (single use, even on failure), then the code is exchanged with the PKCE
   verifier and the ID token is verified (signature, issuer, audience, expiry, nonce).
3. The verified (issuer, subject) is mapped to a platform user through `AuthIdentity`. A new identity becomes a
   new user only when auto-provisioning is enabled; it is never linked to an existing user by e-mail address.
   Organization membership is never granted by login: owners/admins add members explicitly.
4. A session is created: a random 256-bit token is returned once; only its SHA-256 is stored.

Sessions expire absolutely and after inactivity, and can be revoked individually, for all of a user's
sessions, or by an administrator. Resolution updates the idle expiry at most once a minute.
"""

import hashlib
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.config import Settings, get_settings
from src.platform.models import User, UserStatus
from src.platform.repositories import users as users_repo
from src.platform.services import audit

from .models import AuthIdentity, AuthLoginState, AuthSession
from .oidc import OIDCClient, OIDCConfig, OIDCError, Transport, urllib_transport

logger = logging.getLogger("buildsphere.auth")
_RETURN_TO_MAX = 200


class AuthError(Exception):
    def __init__(self, code: str, status: int = 401):
        super().__init__(code)
        self.code, self.status = code, status


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def oidc_config(settings: Settings) -> OIDCConfig:
    if not (settings.oidc_issuer and settings.oidc_client_id and settings.oidc_redirect_uri):
        raise AuthError("oidc_not_configured", 503)
    return OIDCConfig(
        issuer=settings.oidc_issuer,
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret,
        redirect_uri=settings.oidc_redirect_uri,
        scopes=settings.oidc_scopes,
        clock_skew_seconds=settings.oidc_clock_skew_seconds,
        algorithms=settings.oidc_algorithms,
    )


_transport_override: Transport | None = None


def set_transport_for_tests(transport: Transport | None) -> None:
    """Deterministic tests inject a local identity provider; production always uses HTTPS (urllib_transport)."""
    global _transport_override
    _transport_override = transport
    _client.cache_clear()


@lru_cache(maxsize=4)
def _client(config: OIDCConfig) -> OIDCClient:
    return OIDCClient(config, transport=_transport_override or urllib_transport)


def oidc_client(settings: Settings | None = None) -> OIDCClient:
    return _client(oidc_config(settings or get_settings()))


def _safe_return_to(value: str | None) -> str:
    # Only same-site absolute paths: prevents open redirects after login.
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or len(value) > _RETURN_TO_MAX
        or any(ord(char) < 32 for char in value)
    ):
        return "/"
    return value


def provider_hints(settings: Settings) -> dict[str, str]:
    parameter = settings.oidc_broker_parameter
    if parameter not in {"kc_idp_hint", "connection"}:
        return {}
    return {
        method: hint
        for method, hint in (
            ("github", settings.oidc_github_hint),
            ("google", settings.oidc_google_hint),
            ("email", settings.oidc_email_hint),
        )
        if hint and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", hint)
    }


def start_login(db: Session, *, binding: str, return_to: str | None = None, provider: str | None = None) -> str:
    settings = get_settings()
    if settings.auth_mode != "oidc":
        raise AuthError("oidc_not_enabled", 404)
    if not binding or len(binding) < 32 or len(binding) > 256:
        raise AuthError("invalid_binding", 400)
    try:
        login = oidc_client(settings).begin()
    except OIDCError as exc:
        logger.warning("OIDC login could not start: %s", exc.code)
        raise AuthError("identity_provider_unavailable", 503) from None
    authorization_url = login.authorization_url
    if provider:
        hint = provider_hints(settings).get(provider)
        if hint is None:
            raise AuthError("identity_provider_unavailable", 503)
        parts = urlsplit(authorization_url)
        query = parse_qsl(parts.query, keep_blank_values=True)
        query.append((settings.oidc_broker_parameter, hint))
        authorization_url = urlunsplit(parts._replace(query=urlencode(query)))
    now = _now()
    db.add(
        AuthLoginState(
            state_hash=_hash(login.state),
            binding_hash=_hash(binding),
            nonce=login.nonce,
            code_verifier=login.code_verifier,
            return_to=_safe_return_to(return_to),
            expires_at=now + timedelta(seconds=settings.auth_login_state_ttl_seconds),
        )
    )
    db.commit()
    return authorization_url


@dataclass(frozen=True)
class IssuedSession:
    token: str
    session_id: str
    user_id: str
    expires_at: datetime
    return_to: str


def complete_login(db: Session, *, code: str, state: str, binding: str) -> IssuedSession:
    settings = get_settings()
    if settings.auth_mode != "oidc":
        raise AuthError("oidc_not_enabled", 404)
    if not state or not binding or len(state) > 256 or len(binding) > 256:
        raise AuthError("invalid_login_state")
    now = _now()
    row = db.execute(select(AuthLoginState).where(AuthLoginState.state_hash == _hash(state))).scalar_one_or_none()
    if row is None:
        raise AuthError("invalid_login_state")
    # Read everything needed BEFORE consuming (the update clears the verifier, also on the loaded object).
    nonce, verifier, return_to = row.nonce, row.code_verifier, row.return_to
    expired = _aware(row.expires_at) < now
    bound = secrets.compare_digest(row.binding_hash, _hash(binding))
    # Consume first, atomically: a replayed or concurrent callback with the same state can never succeed twice.
    consumed = db.execute(
        update(AuthLoginState)
        .where(AuthLoginState.id == row.id, AuthLoginState.consumed_at.is_(None))
        .values(consumed_at=now, code_verifier="")
    ).rowcount
    db.commit()
    if consumed != 1:
        raise AuthError("login_state_already_used")
    if expired:
        raise AuthError("login_state_expired")
    if not bound:
        raise AuthError("login_state_not_bound_to_this_browser")
    try:
        client = oidc_client(settings)
        identity = client.verify(client.exchange(code, code_verifier=verifier), nonce=nonce)
    except OIDCError as exc:
        logger.warning("OIDC login rejected: %s", exc.code)
        raise AuthError("login_rejected") from None
    user, link = _user_for(
        db, identity.issuer, identity.subject, identity.email, identity.email_verified, identity.name
    )
    link.last_login_at = now
    issued = _create_session(db, user, link, settings, return_to=return_to)
    audit.record(
        db,
        user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        metadata={"method": "oidc", "issuer": identity.issuer, "session_id": issued.session_id},
    )
    db.commit()
    return issued


def _user_for(
    db: Session, issuer: str, subject: str, email: str | None, email_verified: bool, name: str | None
) -> tuple[User, AuthIdentity]:
    link = db.execute(
        select(AuthIdentity).where(AuthIdentity.issuer == issuer, AuthIdentity.subject == subject)
    ).scalar_one_or_none()
    if link is not None:
        user = db.get(User, link.user_id)
        if user is None or user.status != UserStatus.ACTIVE:
            raise AuthError("user_disabled", 403)
        if email:
            link.email = email[:320]
        return user, link
    settings = get_settings()
    if not settings.oidc_auto_provision:
        raise AuthError("identity_not_linked", 403)
    if not email or not email_verified:
        # A new account needs a verified e-mail address from the provider (used for display and contact only).
        raise AuthError("verified_email_required", 403)
    if users_repo.get_by_email(db, email.lower()) is not None:
        # Never link by e-mail alone: an operator must link the identity to the existing user explicitly.
        raise AuthError("identity_not_linked", 403)
    user = users_repo.create(db, email=email.lower(), name=(name or email.split("@")[0])[:200])
    link = AuthIdentity(user_id=user.id, issuer=issuer, subject=subject, email=email[:320])
    db.add(link)
    db.flush()
    audit.record(
        db,
        user_id=user.id,
        action="auth.user_provisioned",
        resource_type="user",
        resource_id=user.id,
        metadata={"issuer": issuer},
    )
    return user, link


def _create_session(
    db: Session, user: User, link: AuthIdentity | None, settings: Settings, *, return_to: str = "/"
) -> IssuedSession:
    now = _now()
    token = secrets.token_urlsafe(32)
    row = AuthSession(
        token_hash=_hash(token),
        user_id=user.id,
        identity_id=link.id if link else None,
        method="oidc",
        expires_at=now + timedelta(seconds=settings.auth_session_ttl_seconds),
        idle_expires_at=now + timedelta(seconds=settings.auth_session_idle_seconds),
        last_seen_at=now,
    )
    db.add(row)
    db.flush()
    return IssuedSession(token, row.id, user.id, row.expires_at, return_to)


def link_identity(db: Session, *, user_id: str, issuer: str, subject: str) -> AuthIdentity:
    """Operator action (scripts/ops.py): links an external identity to an existing user explicitly."""
    if db.get(User, user_id) is None:
        raise AuthError("unknown_user", 404)
    existing = db.execute(
        select(AuthIdentity).where(AuthIdentity.issuer == issuer, AuthIdentity.subject == subject)
    ).scalar_one_or_none()
    if existing is not None:
        raise AuthError("identity_already_linked", 409)
    link = AuthIdentity(user_id=user_id, issuer=issuer, subject=subject)
    db.add(link)
    audit.record(
        db,
        user_id=None,
        action="auth.identity_linked",
        resource_type="user",
        resource_id=user_id,
        metadata={"issuer": issuer},
    )
    db.commit()
    return link


def resolve_session(db: Session, token: str) -> AuthSession | None:
    if not token or len(token) > 256:
        return None
    row = db.execute(select(AuthSession).where(AuthSession.token_hash == _hash(token))).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        return None
    now = _now()
    if _aware(row.expires_at) <= now or _aware(row.idle_expires_at) <= now:
        return None
    if now - _aware(row.last_seen_at) > timedelta(seconds=60):
        settings = get_settings()
        db.execute(
            update(AuthSession)
            .where(AuthSession.id == row.id)
            .values(
                last_seen_at=now,
                idle_expires_at=min(
                    _aware(row.expires_at), now + timedelta(seconds=settings.auth_session_idle_seconds)
                ),
            )
        )
        db.commit()
    return row


def revoke_session(db: Session, session_id: str, *, user_id: str, reason: str, actor_user_id: str | None) -> bool:
    count = db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason[:40])
    ).rowcount
    if count:
        audit.record(
            db,
            user_id=actor_user_id,
            action="auth.session_revoked",
            resource_type="user",
            resource_id=user_id,
            metadata={"session_id": session_id, "reason": reason[:40]},
        )
    db.commit()
    return bool(count)


def revoke_all(db: Session, *, user_id: str, reason: str, actor_user_id: str | None) -> int:
    count = db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason[:40])
    ).rowcount
    audit.record(
        db,
        user_id=actor_user_id,
        action="auth.sessions_revoked",
        resource_type="user",
        resource_id=user_id,
        metadata={"count": int(count or 0), "reason": reason[:40]},
    )
    db.commit()
    return int(count or 0)


def list_sessions(db: Session, user_id: str) -> list[AuthSession]:
    now = _now()
    rows = db.execute(
        select(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .order_by(AuthSession.created_at.desc())
        .limit(50)
    ).scalars()
    return [r for r in rows if _aware(r.expires_at) > now and _aware(r.idle_expires_at) > now]


def purge_expired(db: Session, *, older_than_days: int = 30) -> int:
    """Housekeeping: deletes consumed/expired login states and long-dead sessions (audit history is kept)."""
    cutoff = _now() - timedelta(days=older_than_days)
    n = db.query(AuthLoginState).filter(AuthLoginState.expires_at < _now() - timedelta(hours=1)).delete()
    n += db.query(AuthSession).filter(AuthSession.expires_at < cutoff).delete()
    db.commit()
    return int(n)
