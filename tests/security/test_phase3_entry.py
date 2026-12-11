"""Phase 3 verified entry, onboarding isolation and provider selection regressions."""

import secrets

import pytest
from sqlalchemy import func, select

from src.platform.auth.models import AuthIdentity
from src.platform.models import MembershipRole, Organization, OrganizationMembership
from tests.security.conftest import API_KEY, bearer, login


@pytest.mark.parametrize("name", ["Ada", "A" * 200])
def test_verified_registration_onboards_once_without_manual_namespace(client, db, idp, name):
    token = login(client, idp).json()["session_token"]
    headers = bearer(token)
    first = client.post("/auth/onboarding", headers=headers, json={"name": name})
    assert first.status_code == 200
    assert client.get("/platform/users/me", headers=headers).json()["name"] == name
    assert len(db.execute(select(Organization)).scalar_one().name) <= 200
    second = client.post("/auth/onboarding", headers=headers, json={"name": "Ada Updated"})
    assert second.status_code == 200 and second.json() == first.json()
    assert db.scalar(select(func.count()).select_from(Organization)) == 1
    membership = db.execute(select(OrganizationMembership)).scalar_one()
    identity = db.execute(select(AuthIdentity)).scalar_one()
    assert membership.user_id == identity.user_id
    assert membership.role == MembershipRole.OWNER
    assert client.get("/platform/users/me", headers=headers).json()["name"] == "Ada Updated"


def test_onboarding_rejects_forged_identity_and_privilege_fields(client, db, idp, user):
    assert (
        client.post(
            "/auth/onboarding", headers={"X-API-Key": API_KEY, "X-User-Id": user.id}, json={"name": "Attacker"}
        ).status_code
        == 401
    )
    token = login(client, idp).json()["session_token"]
    assert (
        client.post(
            "/auth/onboarding", headers=bearer(token), json={"name": "Ada", "role": "owner", "user_id": user.id}
        ).status_code
        == 422
    )
    assert db.scalar(select(func.count()).select_from(Organization)) == 0


def test_onboarding_never_joins_another_users_namespace(client, db, idp, project):
    token = login(client, idp).json()["session_token"]
    response = client.post("/auth/onboarding", headers=bearer(token), json={"name": "Ada"})
    assert response.status_code == 200
    assert response.json()["organization_id"] != project.organization_id
    assert client.get(f"/platform/projects/{project.id}", headers=bearer(token)).status_code in {403, 404}


@pytest.mark.parametrize(
    ("parameter", "provider", "hint"),
    [
        ("connection", "github", "github"),
        ("connection", "google", "google-oauth2"),
        ("connection", "email", "email"),
        ("kc_idp_hint", "github", "github"),
    ],
)
def test_configured_broker_hint_preserves_pkce_and_verified_identity(client, idp, env, parameter, provider, hint):
    env(OIDC_BROKER_PARAMETER=parameter, **{f"OIDC_{provider.upper()}_HINT": hint})
    config = client.get("/auth/config", headers={"X-API-Key": API_KEY}).json()
    assert config["methods"] == [provider]
    binding = secrets.token_urlsafe(32)
    response = client.post(
        "/auth/oidc/login",
        headers={"X-API-Key": API_KEY},
        json={"binding": binding, "provider": provider, "return_to": "/onboarding"},
    )
    url = response.json()["authorization_url"]
    assert f"{parameter}={hint}" in url
    code, state = idp.authorize(url)
    completed = client.post(
        "/auth/oidc/callback",
        headers={"X-API-Key": API_KEY},
        json={"binding": binding, "code": code, "state": state},
    )
    assert completed.status_code == 200
    assert completed.json()["return_to"] == "/onboarding"


def test_unconfigured_provider_never_produces_a_decorative_login(client, idp):
    response = client.post(
        "/auth/oidc/login",
        headers={"X-API-Key": API_KEY},
        json={"binding": secrets.token_urlsafe(32), "provider": "google"},
    )
    assert response.status_code == 503
    assert "authorization_url" not in response.json()
