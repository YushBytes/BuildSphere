"""
Resolves the calling platform User — through the provider-neutral identity
boundary in src/platform/identity.py (ADR-012).

The service-level `X-API-Key` (src/auth.py) still guards every route; this
is the separate question of WHICH user is calling. The only implemented
mode is `dev_header`, an UNVERIFIED development stub (`X-User-Id`), refused
in production unless ALLOW_DEV_IDENTITY_HEADER is explicitly enabled. It is
not end-user authentication and must not be described as such. Adopting a
managed identity provider means adding a resolver; authorization code
depends only on the User returned here.
"""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform.database import get_db
from src.platform.identity import resolver_for
from src.platform.models import User
from src.platform.repositories import users as users_repo


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    if settings.auth_mode == "dev_header" and not settings.allow_dev_identity_header:
        # Fail closed: in production (by default) there is no verified way to
        # identify a user yet, so refuse rather than trust a client header.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User authentication is not configured on this server.",
        )
    principal = resolver_for(settings.auth_mode).resolve(request)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing user identity.")
    user = users_repo.get_by_id(db, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user identity.")
    return user
