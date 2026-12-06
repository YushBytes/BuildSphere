"""
Resolves the calling platform User through the provider-neutral identity boundary (src/platform/identity.py,
ADR-012, ADR-019).

The service-level `X-API-Key` (src/auth.py) guards every route; this answers the separate question of WHICH user
is calling:

- `oidc`: a verified server-side session (Authorization: Bearer <session token>), issued after an OIDC login;
- `dev_header`: the UNVERIFIED development stub (`X-User-Id`), refused at startup in production.

After resolution the per-user request limits apply (src/platform/ratelimit.py). Authorization code depends only on
the User returned here.
"""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform import ratelimit
from src.platform.database import get_db
from src.platform.identity import resolver_for
from src.platform.models import User, UserStatus
from src.platform.repositories import users as users_repo


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    if settings.auth_mode == "dev_header" and not settings.allow_dev_identity_header:
        # Fail closed: the development stub was switched off and no verified mode is configured.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User authentication is not configured on this server.",
        )
    principal = resolver_for(settings.auth_mode, db).resolve(request)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid user identity.")
    user = users_repo.get_by_id(db, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user identity.")
    if user.status == UserStatus.DISABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This user is disabled.")
    request.state.principal = principal
    request.state.user_id = user.id
    checks = [(f"user:{user.id}", settings.rate_limit_user_per_minute)]
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        checks.append((f"write:{user.id}", settings.rate_limit_write_per_minute))
    ratelimit.check_many(checks)
    return user
