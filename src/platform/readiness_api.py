"""
GET /platform/readiness (Phase 12): the production readiness evaluation for this deployment. Owners and admins of
at least one organization only (it describes the deployment's security posture). Never returns secret values,
connection strings or tokens.
"""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.database import get_db
from src.platform.models import MembershipRole, OrganizationMembership, User
from src.platform.services.auth import get_current_user

from .readiness import evaluate

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["readiness"])


@router.get("/platform/readiness")
def readiness(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    admin = db.execute(
        select(OrganizationMembership.id).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.role.in_((MembershipRole.OWNER, MembershipRole.ADMIN)),
        )
    ).first()
    if admin is None:
        return JSONResponse(
            status_code=403, content={"detail": "Only organization owners and admins can view readiness."}
        )
    return evaluate(db)
