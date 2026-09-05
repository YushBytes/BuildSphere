import pytest

from src.platform.models import JobStatus, MembershipRole, ProjectStatus
from src.platform.services import authorization, jobs as jobs_service, organizations as organizations_service
from src.platform.services import plugins as plugins_service, projects as projects_service, users as users_service
from src.platform.services.errors import ConflictError, ForbiddenError, NotFoundError
from src.platform.services.plugins import sync_registry


# ── Users ──────────────────────────────────────────────────────────────
def test_create_user_service(db):
    user = users_service.create_user(db, email="a@example.com", name="A")
    assert user.id is not None


def test_create_user_duplicate_email_conflicts(db):
    users_service.create_user(db, email="dup@example.com", name="A")
    with pytest.raises(ConflictError):
        users_service.create_user(db, email="dup@example.com", name="B")


# ── Organizations ──────────────────────────────────────────────────────
def test_create_organization_makes_creator_owner(db, user):
    org = organizations_service.create_organization(db, name="Acme Inc", slug=None, creator=user)
    members = organizations_service.list_members(db, org.id)
    assert len(members) == 1
    assert members[0].user_id == user.id
    assert members[0].role == MembershipRole.OWNER


def test_create_organization_derives_slug_from_name(db, user):
    org = organizations_service.create_organization(db, name="My Cool Org!", slug=None, creator=user)
    assert org.slug == "my-cool-org"


def test_create_organization_slug_collision_gets_suffixed(db, user, other_user):
    org1 = organizations_service.create_organization(db, name="Acme", slug=None, creator=user)
    org2 = organizations_service.create_organization(db, name="Acme", slug=None, creator=other_user)
    assert org1.slug != org2.slug
    assert org2.slug.startswith("acme")


def test_explicit_slug_conflict_raises(db, user, organization):
    with pytest.raises(ConflictError):
        organizations_service.create_organization(db, name="Another", slug="acme-inc", creator=user)


# ── Authorization ──────────────────────────────────────────────────────
def test_require_membership_succeeds_for_member(db, user, organization):
    membership = authorization.require_membership(db, organization_id=organization.id, user=user)
    assert membership.user_id == user.id


def test_require_membership_fails_for_nonmember(db, other_user, organization):
    with pytest.raises(ForbiddenError):
        authorization.require_membership(db, organization_id=organization.id, user=other_user)


def test_require_membership_fails_for_nonexistent_org(db, user):
    with pytest.raises(NotFoundError):
        authorization.require_membership(db, organization_id="does-not-exist", user=user)


def test_require_project_access_blocks_cross_org_user(db, user, other_user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    with pytest.raises(ForbiddenError):
        authorization.require_project_access(db, project_id=project.id, user=other_user)

    # The owner, however, can access it.
    accessed = authorization.require_project_access(db, project_id=project.id, user=user)
    assert accessed.id == project.id


def test_require_project_access_nonexistent_project(db, user):
    with pytest.raises(NotFoundError):
        authorization.require_project_access(db, project_id="does-not-exist", user=user)


# ── Projects / lifecycle ─────────────────────────────────────────────
def test_create_project_derives_slug(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="My Site!", slug=None, description=None, actor=user
    )
    assert project.slug == "my-site"
    assert project.status == ProjectStatus.DRAFT


def test_valid_status_transition(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    updated = projects_service.update_project(
        db, project=project, status=ProjectStatus.BUILDING, actor=user
    )
    assert updated.status == ProjectStatus.BUILDING


def test_invalid_status_transition_rejected(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    # DRAFT -> DEPLOYED is not an allowed direct transition.
    with pytest.raises(ConflictError):
        projects_service.update_project(db, project=project, status=ProjectStatus.DEPLOYED, actor=user)


def test_archive_project_then_reject_updates(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    archived = projects_service.archive_project(db, project=project, actor=user)
    assert archived.is_archived is True

    with pytest.raises(ConflictError):
        projects_service.update_project(db, project=archived, name="New Name", actor=user)


def test_list_projects_excludes_archived_by_default(db, user, organization):
    p1 = projects_service.create_project(
        db, organization_id=organization.id, name="One", slug=None, description=None, actor=user
    )
    projects_service.create_project(
        db, organization_id=organization.id, name="Two", slug=None, description=None, actor=user
    )
    projects_service.archive_project(db, project=p1, actor=user)

    active = projects_service.list_projects(db, organization.id)
    assert len(active) == 1
    assert active[0].name == "Two"

    everything = projects_service.list_projects(db, organization.id, include_archived=True)
    assert len(everything) == 2


# ── Plugins ────────────────────────────────────────────────────────────
def test_enable_and_disable_plugin(db, user, organization):
    sync_registry(db)
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    project_plugin = plugins_service.enable_plugin(
        db, project=project, plugin_slug="booking", configuration={"foo": "bar"}, actor=user
    )
    assert project_plugin.plugin.slug == "booking"

    enabled = plugins_service.list_project_plugins(db, project)
    assert len(enabled) == 1

    plugins_service.disable_plugin(db, project=project, plugin_slug="booking", actor=user)
    assert plugins_service.list_project_plugins(db, project) == []


def test_enable_plugin_twice_conflicts(db, user, organization):
    sync_registry(db)
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    plugins_service.enable_plugin(db, project=project, plugin_slug="booking", configuration={}, actor=user)
    with pytest.raises(ConflictError):
        plugins_service.enable_plugin(db, project=project, plugin_slug="booking", configuration={}, actor=user)


def test_enable_unknown_plugin_not_found(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    with pytest.raises(NotFoundError):
        plugins_service.enable_plugin(db, project=project, plugin_slug="does-not-exist", configuration={}, actor=user)


# ── Jobs ───────────────────────────────────────────────────────────────
def test_job_creation_and_retrieval(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    job = jobs_service.create_job(db, project=project, type_="custom_job", input_={"x": 1}, actor=user)
    assert job.status == JobStatus.QUEUED

    fetched = jobs_service.get_job(db, job.id)
    assert fetched.id == job.id

    jobs = jobs_service.list_jobs(db, project)
    assert len(jobs) == 1


def test_get_nonexistent_job_raises(db):
    with pytest.raises(NotFoundError):
        jobs_service.get_job(db, "does-not-exist")
