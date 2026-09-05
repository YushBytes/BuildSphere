import pytest
from sqlalchemy.exc import IntegrityError

from src.platform.models import (
    Job,
    JobStatus,
    MembershipRole,
    Organization,
    OrganizationMembership,
    Plugin,
    Project,
    ProjectPlugin,
    ProjectStatus,
    User,
)


def test_create_user(db):
    user = User(email="a@example.com", name="A")
    db.add(user)
    db.commit()
    db.refresh(user)

    assert user.id is not None
    assert user.status.value == "active"
    assert user.created_at is not None
    assert user.hashed_password is None


def test_user_email_uniqueness(db):
    db.add(User(email="dup@example.com", name="A"))
    db.commit()
    db.add(User(email="dup@example.com", name="B"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_organization_slug_uniqueness(db):
    db.add(Organization(name="Acme", slug="acme"))
    db.commit()
    db.add(Organization(name="Acme Two", slug="acme"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_membership_links_user_and_org(db):
    org = Organization(name="Acme", slug="acme")
    user = User(email="a@example.com", name="A")
    db.add_all([org, user])
    db.commit()

    membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER)
    db.add(membership)
    db.commit()
    db.refresh(membership)

    assert membership.organization.slug == "acme"
    assert membership.user.email == "a@example.com"
    assert user.memberships[0].role == MembershipRole.OWNER


def test_membership_uniqueness_per_org_user(db):
    org = Organization(name="Acme", slug="acme")
    user = User(email="a@example.com", name="A")
    db.add_all([org, user])
    db.commit()

    db.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER))
    db.commit()
    db.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role=MembershipRole.MEMBER))
    with pytest.raises(IntegrityError):
        db.commit()


def test_project_slug_unique_per_organization_but_not_globally(db):
    org1 = Organization(name="Acme", slug="acme")
    org2 = Organization(name="Beta", slug="beta")
    db.add_all([org1, org2])
    db.commit()

    db.add(Project(organization_id=org1.id, name="P", slug="p"))
    db.add(Project(organization_id=org2.id, name="P", slug="p"))
    db.commit()  # different orgs, same slug -> allowed

    db.add(Project(organization_id=org1.id, name="P2", slug="p"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_project_defaults_and_archive_property(db):
    org = Organization(name="Acme", slug="acme")
    db.add(org)
    db.commit()

    project = Project(organization_id=org.id, name="Site", slug="site")
    db.add(project)
    db.commit()
    db.refresh(project)

    assert project.status == ProjectStatus.DRAFT
    assert project.is_archived is False


def test_plugin_slug_uniqueness(db):
    db.add(Plugin(slug="booking", name="Booking", manifest={}))
    db.commit()
    db.add(Plugin(slug="booking", name="Booking Dup", manifest={}))
    with pytest.raises(IntegrityError):
        db.commit()


def test_project_plugin_relationship_and_uniqueness(db):
    org = Organization(name="Acme", slug="acme")
    db.add(org)
    db.commit()
    project = Project(organization_id=org.id, name="Site", slug="site")
    plugin = Plugin(slug="booking", name="Booking", manifest={"api_routes": ["/api/appointments"]})
    db.add_all([project, plugin])
    db.commit()

    pp = ProjectPlugin(project_id=project.id, plugin_id=plugin.id, version="1.0.0", configuration={})
    db.add(pp)
    db.commit()
    db.refresh(pp)

    assert pp.plugin.slug == "booking"
    assert pp.project.slug == "site"

    dup = ProjectPlugin(project_id=project.id, plugin_id=plugin.id, version="1.0.0", configuration={})
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.commit()


def test_job_lifecycle_fields(db):
    org = Organization(name="Acme", slug="acme")
    db.add(org)
    db.commit()
    project = Project(organization_id=org.id, name="Site", slug="site")
    db.add(project)
    db.commit()

    job = Job(project_id=project.id, type="intent_parse", input={"description": "a gym"})
    db.add(job)
    db.commit()
    db.refresh(job)

    assert job.status == JobStatus.QUEUED
    assert job.started_at is None
    assert job.completed_at is None
    assert job.project.slug == "site"


def test_invalid_foreign_key_reference_is_rejected(db):
    # get_engine() enables PRAGMA foreign_keys=ON for SQLite (see
    # src/platform/database/session.py) so this integrity guarantee holds
    # in tests the same way it does on Postgres in production.
    db.add(Project(organization_id="does-not-exist", name="X", slug="x"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
