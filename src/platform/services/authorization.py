"""
Organization/project access checks.

User -> Organization membership -> Project belongs to organization.

These are plain service-layer functions, not a generic RBAC framework —
Phase 1 only needs "is this user a member of this org" and "does this
project belong to an org this user is a member of", raising a clear
NotFoundError vs ForbiddenError so the API layer can return 404 vs 403
correctly (never leaking whether a resource exists to a user who can't
access it would be a stronger guarantee, but a plain 404-then-403 split is
the right level of rigor for Phase 1).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import MembershipRole, Organization, OrganizationMembership, Project, User
from src.platform.models.project_erasure import ProjectErasure
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo

from .errors import ConflictError, ForbiddenError, NotFoundError


def require_organization(db: Session, organization_id: str) -> Organization:
    org = organizations_repo.get_by_id(db, organization_id)
    if org is None:
        raise NotFoundError(f"Organization {organization_id} not found.")
    return org


def require_membership(db: Session, *, organization_id: str, user: User) -> OrganizationMembership:
    """Organization must exist AND the user must be a member of it."""
    require_organization(db, organization_id)
    membership = organizations_repo.get_membership(db, organization_id=organization_id, user_id=user.id)
    if membership is None:
        raise ForbiddenError(f"User {user.id} is not a member of organization {organization_id}.")
    return membership


def require_project_access(db: Session, *, project_id: str, user: User) -> Project:
    """Project must exist AND belong to an organization the user is a member of."""
    project, _membership = _project_and_membership(db, project_id=project_id, user=user)
    return project


# Roles allowed to change a project's settings, lifecycle status, archive
# state, or enabled plugins. Plain MEMBERs can read projects and start
# work on them (jobs, intent parsing, runs) but not administer them.
PROJECT_ADMIN_ROLES = frozenset({MembershipRole.OWNER, MembershipRole.ADMIN})


def require_project_admin(db: Session, *, project_id: str, user: User) -> Project:
    """Like require_project_access, but the user's role must be OWNER or ADMIN."""
    project, membership = _project_and_membership(db, project_id=project_id, user=user)
    if membership.role not in PROJECT_ADMIN_ROLES:
        raise ForbiddenError(
            f"User {user.id} needs the owner or admin role to administer project {project_id}."
        )
    return project


def require_initiator_or_admin(db: Session, *, project: Project, user: User, created_by: str | None, action: str) -> None:
    """
    Least privilege for stopping or re-running work (Phase 12): the member who started it, or an owner/admin.
    Other members can see the work but not cancel or resume it.
    """
    membership = organizations_repo.get_membership(db, organization_id=project.organization_id, user_id=user.id)
    if membership is None:
        raise ForbiddenError(f"User {user.id} does not have access to project {project.id}.")
    if membership.role in PROJECT_ADMIN_ROLES or (created_by is not None and created_by == user.id):
        return
    raise ForbiddenError(f"Only the member who started this work or an owner/admin can {action} it.")


def _project_and_membership(db: Session, *, project_id: str, user: User):
    project = projects_repo.get_by_id(db, project_id)
    if project is None:
        raise NotFoundError(f"Project {project_id} not found.")

    membership = organizations_repo.get_membership(
        db, organization_id=project.organization_id, user_id=user.id
    )
    if membership is None:
        raise ForbiddenError(f"User {user.id} does not have access to project {project_id}.")
    if db.scalar(select(ProjectErasure.id).where(ProjectErasure.target_project_id == project_id)):
        raise ConflictError("This project is fenced for permanent erasure.")
    return project, membership
