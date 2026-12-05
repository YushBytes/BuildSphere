from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import User
from src.platform.repositories import organizations as organizations_repo
from src.platform.schemas.organization import (
    OrganizationCreate,
    OrganizationMembershipRead,
    OrganizationMemberRead,
    OrganizationRead,
)
from src.platform.services import authorization, organizations as organizations_service
from src.platform.services.auth import get_current_user
from .deps import get_db, get_org_membership

router = APIRouter(prefix="/platform/organizations", tags=["platform-organizations"])


@router.post("", response_model=OrganizationRead, status_code=201)
def create_organization(
    payload: OrganizationCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    return organizations_service.create_organization(
        db, name=payload.name, slug=payload.slug, creator=current_user
    )


@router.get("", response_model=List[OrganizationMembershipRead])
def list_my_organizations(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Organizations the current user is a member of (only the caller's own memberships)."""
    return [
        OrganizationMembershipRead(organization=OrganizationRead.model_validate(m.organization), role=m.role)
        for m in organizations_repo.list_for_user(db, current_user.id)
    ]


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(organization_id: str, db: Session = Depends(get_db), _membership=Depends(get_org_membership)):
    return authorization.require_organization(db, organization_id)


@router.get("/{organization_id}/members", response_model=List[OrganizationMemberRead])
def list_members(organization_id: str, db: Session = Depends(get_db), _membership=Depends(get_org_membership)):
    return organizations_service.list_members(db, organization_id)
