from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from src.platform.models import MembershipRole, Organization, OrganizationMembership


def create(db: Session, *, name: str, slug: str) -> Organization:
    org = Organization(name=name, slug=slug)
    db.add(org)
    db.flush()
    return org


def get_by_id(db: Session, organization_id: str) -> Optional[Organization]:
    return db.get(Organization, organization_id)


def get_by_slug(db: Session, slug: str) -> Optional[Organization]:
    return db.execute(select(Organization).where(Organization.slug == slug)).scalar_one_or_none()


def add_member(
    db: Session, *, organization_id: str, user_id: str, role: MembershipRole
) -> OrganizationMembership:
    membership = OrganizationMembership(organization_id=organization_id, user_id=user_id, role=role)
    db.add(membership)
    db.flush()
    return membership


def get_membership(db: Session, *, organization_id: str, user_id: str) -> Optional[OrganizationMembership]:
    return db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
    ).scalar_one_or_none()


def list_for_user(db: Session, user_id: str) -> List[OrganizationMembership]:
    stmt = (
        select(OrganizationMembership)
        .options(joinedload(OrganizationMembership.organization))
        .where(OrganizationMembership.user_id == user_id)
        .order_by(OrganizationMembership.created_at)
    )
    return list(db.execute(stmt).scalars().unique().all())


def list_members(db: Session, organization_id: str) -> List[OrganizationMembership]:
    return list(
        db.execute(
            select(OrganizationMembership)
            .options(joinedload(OrganizationMembership.user))
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.created_at)
        ).scalars()
    )
