"""
Provider-neutral identity boundary (Phase 3, ADR-012).

Every platform route asks one question — "which principal is calling?" —
through `IdentityResolver`. Authorization (organizations, roles, project
access) depends only on the resolved `Principal`, never on how it was
established, so adopting a managed identity provider later means adding a
resolver here and nothing else.

Supported modes (AUTH_MODE):

- `dev_header` (the only implemented mode): the caller names an existing
  user in `X-User-Id`. THIS IS NOT AUTHENTICATION. Anyone holding the
  service API key can claim any user id. It exists for local development
  and integration tests, and is refused in production unless
  ALLOW_DEV_IDENTITY_HEADER is explicitly enabled.

Any other AUTH_MODE fails closed at startup: no vendor has been chosen, and
no unverified mode is silently accepted.

A managed-provider resolver must: verify token signature, issuer, audience
and expiry against the provider's published keys; map (issuer, subject) to
a platform user through an explicit link table (never by e-mail alone);
and return None (-> 401) for anything it cannot verify.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from fastapi import Request

SUPPORTED_AUTH_MODES = ("dev_header",)


@dataclass(frozen=True)
class Principal:
    user_id: str
    # How the identity was established. "dev_header" is an unverified claim.
    method: Literal["dev_header"]
    verified: bool
    issuer: str | None = None
    subject: str | None = None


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


def resolver_for(mode: str) -> IdentityResolver:
    if mode == "dev_header":
        return DevHeaderResolver()
    raise ValueError(
        f"AUTH_MODE {mode!r} is not supported; supported: {', '.join(SUPPORTED_AUTH_MODES)}. "
        "A managed identity provider has not been chosen yet (ADR-012)."
    )
