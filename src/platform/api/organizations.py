from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import User
from src.platform.schemas.organization import OrganizationCreate, OrganizationMemberRead, OrganizationRead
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


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(organization_id: str, db: Session = Depends(get_db), _membership=Depends(get_org_membership)):
    return authorization.require_organization(db, organization_id)


@router.get("/{organization_id}/members", response_model=List[OrganizationMemberRead])
def list_members(organization_id: str, db: Session = Depends(get_db), _membership=Depends(get_org_membership)):
    return organizations_service.list_members(db, organization_id)
