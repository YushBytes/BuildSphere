"""
Authentication routes (Phase 12, ADR-019). Called only by the BuildSphere web server, which holds the service API
key, keeps the browser binding and the session token in httpOnly cookies, and never exposes either to page code.

- POST /auth/oidc/login     {binding, return_to?}      -> {authorization_url}
- POST /auth/oidc/callback  {code, state, binding}     -> {session_token, expires_at, return_to, user}
- POST /auth/logout          (Bearer session)          -> {revoked, end_session_url}
- GET  /auth/sessions        (Bearer session)          -> the caller's active sessions (never tokens)
- DELETE /auth/sessions/{id} (Bearer session)          -> revoke one of the caller's sessions
- POST /auth/sessions/revoke-all (Bearer session)      -> revoke every session of the caller
- GET  /auth/config                                    -> mode and whether OIDC is configured (no secrets)

Failures answer a generic code; provider responses, tokens and claims are never echoed.
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.config import get_settings
from src.platform.database import get_db
from src.platform.identity import bearer_token
from src.platform.models import User
from src.platform.services.auth import get_current_user

from . import service
from .service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(require_api_key)])


def _error(exc: AuthError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={
            "code": exc.code,
            "detail": "Authentication failed." if exc.status == 401 else exc.code.replace("_", " "),
        },
    )


class LoginStart(BaseModel):
    binding: str = Field(min_length=32, max_length=256)
    return_to: str | None = Field(default=None, max_length=200)
    provider: Literal["github", "google", "email"] | None = None


class LoginComplete(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=256)
    binding: str = Field(min_length=32, max_length=256)


@router.get("/config")
def config() -> dict:
    s = get_settings()
    return {
        "mode": s.auth_mode,
        "methods": list(service.provider_hints(s)),
        "oidc_configured": bool(s.oidc_issuer and s.oidc_client_id and s.oidc_redirect_uri),
        "auto_provision": s.oidc_auto_provision,
        "session_ttl_seconds": s.auth_session_ttl_seconds,
        "session_idle_seconds": s.auth_session_idle_seconds,
    }


@router.post("/oidc/login")
def oidc_login(body: LoginStart, db: Session = Depends(get_db)):
    try:
        return {
            "authorization_url": service.start_login(
                db, binding=body.binding, return_to=body.return_to, provider=body.provider
            )
        }
    except AuthError as exc:
        db.rollback()
        return _error(exc)


@router.post("/oidc/callback")
def oidc_callback(body: LoginComplete, db: Session = Depends(get_db)):
    try:
        issued = service.complete_login(db, code=body.code, state=body.state, binding=body.binding)
    except AuthError as exc:
        db.rollback()
        return _error(exc)
    user = db.get(User, issued.user_id)
    return {
        "session_token": issued.token,
        "session_id": issued.session_id,
        "expires_at": issued.expires_at.isoformat(),
        "return_to": issued.return_to,
        "user": {"id": issued.user_id, "name": user.name if user else None, "email": user.email if user else None},
    }


def _session_view(row, current_id: str | None) -> dict:  # noqa: ANN001
    def iso(v: datetime | None) -> str | None:
        return v.isoformat() if v else None

    return {
        "id": row.id,
        "method": row.method,
        "created_at": iso(row.created_at),
        "last_seen_at": iso(row.last_seen_at),
        "expires_at": iso(row.expires_at),
        "idle_expires_at": iso(row.idle_expires_at),
        "current": row.id == current_id,
    }


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    token = bearer_token(request)
    revoked = False
    if token:
        row = service.resolve_session(db, token)
        if row is not None:
            revoked = service.revoke_session(
                db, row.id, user_id=row.user_id, reason="logout", actor_user_id=row.user_id
            )
    end_session = None
    if get_settings().auth_mode == "oidc":
        try:
            end_session = service.oidc_client().end_session_url()
        except AuthError:
            end_session = None
    return {"revoked": revoked, "end_session_url": end_session}


@router.get("/sessions")
def sessions(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current = getattr(getattr(request.state, "principal", None), "session_id", None)
    return {"items": [_session_view(r, current) for r in service.list_sessions(db, user.id)]}


@router.delete("/sessions/{session_id}")
def revoke(session_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not service.revoke_session(db, session_id, user_id=user.id, reason="revoked_by_user", actor_user_id=user.id):
        return JSONResponse(status_code=404, content={"code": "session_not_found", "detail": "No such active session."})
    return {"revoked": True}


@router.post("/sessions/revoke-all")
def revoke_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"revoked": service.revoke_all(db, user_id=user.id, reason="revoked_all_by_user", actor_user_id=user.id)}


class OnboardingProfile(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=1, max_length=200)


@router.post("/onboarding")
def onboarding(body: OnboardingProfile, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from .onboarding import complete_onboarding

    if get_settings().auth_mode != "oidc":
        return JSONResponse(status_code=403, content={"code": "verified_identity_required"})
    name = body.name.strip()
    if not name:
        return JSONResponse(status_code=422, content={"code": "name_required"})
    return complete_onboarding(db, user=user, name=name)
