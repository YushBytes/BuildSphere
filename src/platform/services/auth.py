"""
User identity abstraction for the platform API — NOT end-user authentication.

--------------------------------------------------------------------------
IMPORTANT DISTINCTION (read before wiring this into anything real)
--------------------------------------------------------------------------
Phase 0's `X-API-Key` header (src/auth.py) is SERVICE-level authentication:
it answers "is this caller allowed to talk to the BuildSphere API/platform
service at all?" It stays in place, unchanged, in front of every endpoint
below — see api.py and src/platform/api/router.py.

This module answers a *different* question: "which platform User is making
this request?" Phase 1 has no login flow (no password auth, no Google
OAuth) — those are explicitly out of scope. So for now, identity is
supplied by an `X-User-Id` header naming an existing User row, and this
module only verifies that user exists. This is a development/integration
stub that lets the organization/project authorization layer (see
authorization.py) be built and tested now, against a real shape, without
pretending a real login system exists.

When real authentication (Phase 2+, e.g. Google OAuth) lands, only
`get_current_user()` below needs to change — it should start deriving the
user from a verified session/JWT instead of a trusted header. Every
downstream authorization check already depends on the abstraction, not on
the header.
--------------------------------------------------------------------------
"""
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform.database import get_db
from src.platform.models import User
from src.platform.repositories import users as users_repo


def get_current_user(
    x_user_id: str = Header(..., alias="X-User-Id", description="Development-only user identity stub."),
    db: Session = Depends(get_db),
) -> User:
    if not get_settings().allow_dev_identity_header:
        # Fail closed: in production (by default) there is no trusted way to
        # identify a user yet, so refuse rather than trust a client header.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User authentication is not configured on this server.",
        )
    user = users_repo.get_by_id(db, x_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user identity.")
    return user
