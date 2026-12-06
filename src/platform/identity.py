"""
Provider-neutral identity boundary (Phase 3, ADR-012; Phase 12, ADR-019).

Every platform route asks one question, "which principal is calling?", through an `IdentityResolver`.
Authorization (organizations, roles, project access) depends only on the resolved `Principal`, never on how it
was established.

Modes (AUTH_MODE):

- `oidc` (production; the default when ENVIRONMENT=production): the caller presents a BuildSphere session token
  (`Authorization: Bearer <token>`) issued after an OpenID Connect login whose ID token was cryptographically
  verified (src/platform/auth). The token is opaque; only its SHA-256 is stored server-side. `X-User-Id` is
  ignored entirely in this mode.
- `dev_header` (development and tests only): the caller names an existing user in `X-User-Id`. THIS IS NOT
  AUTHENTICATION: anyone holding the service API key can claim any user id. It is refused at startup when
  ENVIRONMENT=production, with no override.

Any other AUTH_MODE fails closed at startup.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from fastapi import Request

SUPPORTED_AUTH_MODES = ("dev_header", "oidc")


@dataclass(frozen=True)
class Principal:
    user_id: str
    # How the identity was established. "dev_header" is an unverified claim; "oidc" is a verified session.
    method: Literal["dev_header", "oidc"]
    verified: bool
    session_id: str | None = None


class IdentityResolver(Protocol):
    method: str

    def resolve(self, request: Request) -> Principal | None:
        """Returns the caller's principal, or None when no acceptable credential is present."""
        ...


class DevHeaderResolver:
    """Development-only: trusts `X-User-Id`. Never treat the result as authenticated."""

    method = "dev_header"

    def resolve(self, request: Request) -> Principal | None:
        user_id = (request.headers.get("X-User-Id") or "").strip()
        if not user_id or len(user_id) > 64:
            return None
        return Principal(user_id=user_id, method="dev_header", verified=False)


def bearer_token(request: Request) -> str | None:
    value = request.headers.get("Authorization") or ""
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip() or len(token) > 256:
        return None
    return token.strip()


class SessionResolver:
    """Production: a verified server-side session (issued after an OIDC login)."""

    method = "oidc"

    def __init__(self, db):  # noqa: ANN001 — a SQLAlchemy Session; imported lazily to keep this module light
        self.db = db

    def resolve(self, request: Request) -> Principal | None:
        from src.platform.auth.service import resolve_session

        token = bearer_token(request)
        if token is None:
            return None
        session = resolve_session(self.db, token)
        if session is None:
            return None
        return Principal(user_id=session.user_id, method="oidc", verified=True, session_id=session.id)


def resolver_for(mode: str, db=None) -> IdentityResolver:  # noqa: ANN001
    if mode == "dev_header":
        return DevHeaderResolver()
    if mode == "oidc":
        if db is None:
            raise ValueError("The oidc resolver needs a database session.")
        return SessionResolver(db)
    raise ValueError(f"AUTH_MODE {mode!r} is not supported; supported: {', '.join(SUPPORTED_AUTH_MODES)}.")
