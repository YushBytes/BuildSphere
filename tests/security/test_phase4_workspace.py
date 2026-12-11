"""Portfolio endpoints keep verified identity and tenant ownership independent of the local UI mode."""

from datetime import UTC, datetime

from tests.security.conftest import API_KEY, bearer, login


def test_signed_identity_cannot_discover_or_modify_another_workspace(client, idp, project):
    token = login(client, idp).json()["session_token"]
    h = bearer(token)
    own = client.post("/auth/onboarding", headers=h, json={"name": "Portfolio reviewer"}).json()["organization_id"]
    response = client.post(f"/platform/organizations/{own}/projects", headers=h, json={"name": "Own private project"})
    assert response.status_code == 201
    own_id = response.json()["id"]
    no_service_key = {key: value for key, value in h.items() if key.lower() != "x-api-key"}
    assert client.get(f"/platform/organizations/{own}/workspace", headers=no_service_key).status_code == 401
    assert client.get(f"/platform/projects/{own_id}/workspace", headers=no_service_key).status_code == 401
    assert (
        client.post(
            f"/platform/organizations/{own}/workspace/classify",
            headers=no_service_key,
            json={"text": "Explain the source"},
        ).status_code
        == 401
    )
    page = client.get(f"/platform/organizations/{own}/workspace", headers=h).json()
    assert [entry["project"]["id"] for entry in page["items"]] == [own_id]
    assert client.get(f"/platform/organizations/{project.organization_id}/workspace", headers=h).status_code == 403
    assert client.get(f"/platform/projects/{project.id}/workspace", headers=h).status_code == 403
    assert client.post(f"/platform/projects/{project.id}/restore", headers=h).status_code == 403
    assert (
        client.post(
            f"/platform/projects/{project.id}/visit",
            headers=h,
            json={"tool": "overview", "observed_at": datetime.now(UTC).isoformat()},
        ).status_code
        == 403
    )
    assert (
        client.get(f"/platform/organizations/{own}/workspace", headers=h, params={"q": project.name}).json()["total"]
        == 0
    )
    assert (
        client.patch(
            f"/platform/projects/{own_id}",
            headers=h,
            json={"name": "Changed", "organization_id": project.organization_id},
        ).status_code
        == 422
    )


def test_unverified_header_cannot_access_portfolio_in_oidc_mode(client, idp, project, user):
    h = {"X-API-Key": API_KEY, "X-User-Id": user.id}
    assert client.get(f"/platform/organizations/{project.organization_id}/workspace", headers=h).status_code == 401
    assert (
        client.post(
            f"/platform/organizations/{project.organization_id}/workspace/classify",
            headers=h,
            json={"text": "https://github.com/example/relay"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/platform/projects/{project.id}/visit",
            headers=h,
            json={"tool": "overview", "observed_at": datetime.now(UTC).isoformat()},
        ).status_code
        == 401
    )
