"""Personal entry through existing tenant models, without granting access to another tenant."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.platform.models import MembershipRole, Organization, User
from src.platform.repositories import organizations
from src.platform.services import audit


def complete_onboarding(db: Session, *, user: User, name: str) -> dict:
    # Serialize entry for the same account on PostgreSQL. SQLite's uniqueness constraint
    # and transaction rollback handle the competing-insert case.
    db.execute(select(User).where(User.id == user.id).with_for_update()).scalar_one()
    user.name = name
    memberships = organizations.list_for_user(db, user.id)
    if memberships:
        db.commit()
        return {"ready": True, "organization_id": memberships[0].organization_id}
    slug = f"personal-{user.id}"
    try:
        # The profile accepts 200 characters; its generated namespace must also
        # fit Organization.name on PostgreSQL without truncating the profile.
        namespace_name = f"{name}'s projects"[:200]
        org = organizations.create(db, name=namespace_name, slug=slug)
        organizations.add_member(db, organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER)
        audit.record(
            db,
            user_id=user.id,
            action="auth.onboarding_completed",
            resource_type="user",
            resource_id=user.id,
            metadata={"personal_namespace": True},
        )
        db.commit()
        return {"ready": True, "organization_id": org.id}
    except IntegrityError:
        db.rollback()
        # Never join an arbitrary namespace on conflict. Confirm both the reserved
        # personal slug and an existing membership for the verified account.
        existing = db.execute(select(Organization).where(Organization.slug == slug)).scalar_one_or_none()
        membership = (
            organizations.get_membership(db, organization_id=existing.id, user_id=user.id) if existing else None
        )
        if membership is None:
            raise
        return {"ready": True, "organization_id": membership.organization_id}
