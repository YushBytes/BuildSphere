"""
Role enforcement for administrative project actions, and fail-closed
behavior of the X-User-Id development identity stub in production.
"""
import os

import pytest

from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.services.plugins import sync_registry

API_KEY = os.environ["API_KEY"]


def auth(user_id: str) -> dict:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def project(db, organization):
    p = projects_repo.create(db, organization_id=organization.id, name="Site", slug="site", description=None)
    db.commit()
    db.refresh(p)
    return p


def _join(db, organization, user, role):
    organizations_repo.add_member(db, organization_id=organization.id, user_id=user.id, role=role)
    db.commit()


@pytest.mark.parametrize("role,expected", [
    (MembershipRole.MEMBER, 403),
    (MembershipRole.ADMIN, 200),
])
def test_update_project_requires_admin_role(client, db, organization, project, other_user, role, expected):
    _join(db, organization, other_user, role)
    r = client.patch(f"/platform/projects/{project.id}", json={"name": "Renamed"}, headers=auth(other_user.id))
    assert r.status_code == expected


@pytest.mark.parametrize("role,expected", [
    (MembershipRole.MEMBER, 403),
    (MembershipRole.ADMIN, 200),
])
def test_archive_project_requires_admin_role(client, db, organization, project, other_user, role, expected):
    _join(db, organization, other_user, role)
    r = client.post(f"/platform/projects/{project.id}/archive", headers=auth(other_user.id))
    assert r.status_code == expected


def test_member_cannot_enable_or_disable_plugins_but_admin_and_owner_can(
    client, db, user, organization, project, other_user
):
    sync_registry(db)
    _join(db, organization, other_user, MembershipRole.MEMBER)
    url = f"/platform/projects/{project.id}/plugins"

    assert client.post(url, json={"plugin_slug": "booking"}, headers=auth(other_user.id)).status_code == 403
    assert client.post(url, json={"plugin_slug": "booking"}, headers=auth(user.id)).status_code == 201  # owner
    assert client.delete(f"{url}/booking", headers=auth(other_user.id)).status_code == 403
    assert client.delete(f"{url}/booking", headers=auth(user.id)).status_code == 204


def test_member_keeps_read_and_work_access(client, db, organization, project, other_user):
    _join(db, organization, other_user, MembershipRole.MEMBER)
    assert client.get(f"/platform/projects/{project.id}", headers=auth(other_user.id)).status_code == 200
    assert client.get(f"/platform/projects/{project.id}/plugins", headers=auth(other_user.id)).status_code == 200
    assert client.get(f"/platform/projects/{project.id}/jobs", headers=auth(other_user.id)).status_code == 200


def test_non_member_still_forbidden_from_admin_actions(client, project, other_user):
    r = client.post(f"/platform/projects/{project.id}/archive", headers=auth(other_user.id))
    assert r.status_code == 403


# ── X-User-Id fail-closed in production ─────────────────────────────

@pytest.fixture()
def settings_env(monkeypatch):
    from src import config as config_module

    def _apply(**env):
        for key, value in env.items():
            if value is None:
                monkeypatch.delenv(key, raising=False)
            else:
                monkeypatch.setenv(key, value)
        config_module.get_settings.cache_clear()

    yield _apply
    config_module.get_settings.cache_clear()


def test_production_never_starts_with_the_development_identity(settings_env):
    """Phase 12: there is no override; the development identity cannot run in production at all."""
    from src import config as config_module

    for env in ({"ALLOW_DEV_IDENTITY_HEADER": None, "AUTH_MODE": None},
                {"ALLOW_DEV_IDENTITY_HEADER": "true", "AUTH_MODE": "dev_header"}):
        settings_env(ENVIRONMENT="production", LLM_BUDGET_POLICY="enforce", **env)
        with pytest.raises(ValueError, match="insecure production configuration"):
            config_module.get_settings()
    settings_env(ENVIRONMENT="development", AUTH_MODE=None, ALLOW_DEV_IDENTITY_HEADER=None)


def test_dev_identity_header_can_be_disabled_in_development(client, user, settings_env):
    settings_env(ENVIRONMENT="development", ALLOW_DEV_IDENTITY_HEADER="false")
    assert client.get("/platform/users/me", headers=auth(user.id)).status_code == 503
