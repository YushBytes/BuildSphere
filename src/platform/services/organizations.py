from typing import List, Optional

from sqlalchemy.orm import Session

from src.platform.models import MembershipRole, Organization, OrganizationMembership, User
from src.platform.repositories import organizations as organizations_repo
from src.security import slugify
from . import audit
from .errors import ConflictError


def _unique_slug(db: Session, base: str) -> str:
    slug = slugify(base, default="organization")
    candidate = slug
    suffix = 2
    while organizations_repo.get_by_slug(db, candidate) is not None:
        candidate = f"{slug}-{suffix}"
        suffix += 1
    return candidate


def create_organization(db: Session, *, name: str, slug: Optional[str], creator: User) -> Organization:
    """Creates the organization and makes the creator its OWNER, atomically."""
    if slug:
        slug = slugify(slug, default="organization")
        if organizations_repo.get_by_slug(db, slug) is not None:
            raise ConflictError(f"Organization slug {slug!r} is already in use.")
    else:
        slug = _unique_slug(db, name)

    org = organizations_repo.create(db, name=name, slug=slug)
    organizations_repo.add_member(db, organization_id=org.id, user_id=creator.id, role=MembershipRole.OWNER)
    audit.record(
        db, action="organization.created", resource_type="organization", resource_id=org.id,
        organization_id=org.id, user_id=creator.id,
    )
    db.commit()
    db.refresh(org)
    return org


def list_members(db: Session, organization_id: str) -> List[OrganizationMembership]:
    return organizations_repo.list_members(db, organization_id)
