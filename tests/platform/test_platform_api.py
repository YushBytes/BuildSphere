import os

from src.platform.services.plugins import sync_registry

API_KEY = os.environ["API_KEY"]


def auth(user_id: str) -> dict:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


# ── Authentication ───────────────────────────────────────────────────
def test_platform_endpoint_requires_api_key(client):
    r = client.post("/platform/users", json={"email": "a@example.com", "name": "A"})
    assert r.status_code == 401


def test_platform_endpoint_rejects_invalid_api_key(client):
    r = client.post(
        "/platform/users",
        json={"email": "a@example.com", "name": "A"},
        headers={"X-API-Key": "wrong"},
    )
    assert r.status_code == 401


def test_valid_api_key_but_missing_user_id_header_rejected(client):
    r = client.get("/platform/users/me", headers={"X-API-Key": API_KEY})
    assert r.status_code == 401  # no identity presented (identity boundary, ADR-012)


def test_valid_api_key_but_unknown_user_id_rejected(client):
    r = client.get("/platform/users/me", headers={"X-API-Key": API_KEY, "X-User-Id": "does-not-exist"})
    assert r.status_code == 401


# ── Users ────────────────────────────────────────────────────────────
def test_create_user_and_get_me(client):
    r = client.post("/platform/users", json={"email": "a@example.com", "name": "A"}, headers={"X-API-Key": API_KEY})
    assert r.status_code == 201
    user_id = r.json()["id"]

    r2 = client.get("/platform/users/me", headers=auth(user_id))
    assert r2.status_code == 200
    assert r2.json()["email"] == "a@example.com"


def test_create_user_duplicate_email_conflicts(client):
    payload = {"email": "dup@example.com", "name": "A"}
    client.post("/platform/users", json=payload, headers={"X-API-Key": API_KEY})
    r = client.post("/platform/users", json=payload, headers={"X-API-Key": API_KEY})
    assert r.status_code == 409


def test_create_user_invalid_email_rejected(client):
    r = client.post(
        "/platform/users", json={"email": "not-an-email", "name": "A"}, headers={"X-API-Key": API_KEY}
    )
    assert r.status_code == 422


# ── Organizations ────────────────────────────────────────────────────
def _create_user(client, email="owner@example.com") -> str:
    r = client.post("/platform/users", json={"email": email, "name": "Owner"}, headers={"X-API-Key": API_KEY})
    return r.json()["id"]


def test_create_and_get_organization(client):
    user_id = _create_user(client)
    r = client.post("/platform/organizations", json={"name": "Acme Inc"}, headers=auth(user_id))
    assert r.status_code == 201
    org_id = r.json()["id"]
    assert r.json()["slug"] == "acme-inc"

    r2 = client.get(f"/platform/organizations/{org_id}", headers=auth(user_id))
    assert r2.status_code == 200


def test_organization_membership_lists_creator_as_owner(client):
    user_id = _create_user(client)
    org = client.post("/platform/organizations", json={"name": "Acme"}, headers=auth(user_id)).json()

    r = client.get(f"/platform/organizations/{org['id']}/members", headers=auth(user_id))
    assert r.status_code == 200
    members = r.json()
    assert len(members) == 1
    assert members[0]["role"] == "owner"
    assert members[0]["user"]["id"] == user_id


def test_nonmember_cannot_access_organization(client):
    owner_id = _create_user(client, "owner2@example.com")
    stranger_id = _create_user(client, "stranger@example.com")
    org = client.post("/platform/organizations", json={"name": "Acme"}, headers=auth(owner_id)).json()

    r = client.get(f"/platform/organizations/{org['id']}", headers=auth(stranger_id))
    assert r.status_code == 403


def test_list_my_organizations_returns_only_own_memberships(client):
    owner_id = _create_user(client, "lister@example.com")
    stranger_id = _create_user(client, "other-lister@example.com")
    mine = client.post("/platform/organizations", json={"name": "Mine"}, headers=auth(owner_id)).json()
    client.post("/platform/organizations", json={"name": "Theirs"}, headers=auth(stranger_id))

    r = client.get("/platform/organizations", headers=auth(owner_id))
    assert r.status_code == 200
    assert [(m["organization"]["id"], m["role"]) for m in r.json()] == [(mine["id"], "owner")]
    assert client.get("/platform/organizations", headers={"X-API-Key": API_KEY}).status_code == 401


def test_get_nonexistent_organization_is_404(client):
    user_id = _create_user(client)
    r = client.get("/platform/organizations/does-not-exist", headers=auth(user_id))
    assert r.status_code == 404


# ── Projects ─────────────────────────────────────────────────────────
def _create_org(client, user_id, name="Acme") -> dict:
    return client.post("/platform/organizations", json={"name": name}, headers=auth(user_id)).json()


def test_create_and_get_project(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)

    r = client.post(
        f"/platform/organizations/{org['id']}/projects",
        json={"name": "My Site"}, headers=auth(user_id),
    )
    assert r.status_code == 201
    project = r.json()
    assert project["status"] == "draft"
    assert project["slug"] == "my-site"

    r2 = client.get(f"/platform/projects/{project['id']}", headers=auth(user_id))
    assert r2.status_code == 200


def test_list_projects_for_organization(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    client.post(f"/platform/organizations/{org['id']}/projects", json={"name": "One"}, headers=auth(user_id))
    client.post(f"/platform/organizations/{org['id']}/projects", json={"name": "Two"}, headers=auth(user_id))

    r = client.get(f"/platform/organizations/{org['id']}/projects", headers=auth(user_id))
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_unauthorized_project_access_by_id_guessing(client):
    owner_id = _create_user(client, "owner3@example.com")
    stranger_id = _create_user(client, "stranger3@example.com")
    org = _create_org(client, owner_id, "Acme3")
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Secret"}, headers=auth(owner_id)
    ).json()

    r = client.get(f"/platform/projects/{project['id']}", headers=auth(stranger_id))
    assert r.status_code == 403


def test_update_project_status_transition(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()

    r = client.patch(
        f"/platform/projects/{project['id']}", json={"status": "building"}, headers=auth(user_id)
    )
    assert r.status_code == 200
    assert r.json()["status"] == "building"


def test_invalid_status_transition_returns_409(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()

    r = client.patch(
        f"/platform/projects/{project['id']}", json={"status": "deployed"}, headers=auth(user_id)
    )
    assert r.status_code == 409


def test_archive_project(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()

    r = client.post(f"/platform/projects/{project['id']}/archive", headers=auth(user_id))
    assert r.status_code == 200
    assert r.json()["is_archived"] is True


# ── Plugin registry ──────────────────────────────────────────────────
def test_list_plugins_registry(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    r = client.get("/platform/plugins", headers=auth(user_id))
    assert r.status_code == 200
    assert len(r.json()) > 0


def test_enable_and_disable_plugin_via_api(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()

    r = client.post(
        f"/platform/projects/{project['id']}/plugins",
        json={"plugin_slug": "booking", "configuration": {}}, headers=auth(user_id),
    )
    assert r.status_code == 201

    r2 = client.get(f"/platform/projects/{project['id']}/plugins", headers=auth(user_id))
    assert len(r2.json()) == 1

    r3 = client.delete(f"/platform/projects/{project['id']}/plugins/booking", headers=auth(user_id))
    assert r3.status_code == 204

    r4 = client.get(f"/platform/projects/{project['id']}/plugins", headers=auth(user_id))
    assert len(r4.json()) == 0


# ── Jobs (read-only history; creation retired in Phase 3) ────────────
def _project_with_job(client, user_id, org_name="Acme"):
    from src.platform.database import get_session_factory
    from src.platform.repositories import jobs as jobs_repo

    org = _create_org(client, user_id, org_name)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()
    session = get_session_factory()()
    try:
        job = jobs_repo.create(session, project_id=project["id"], type_="boom_run", input_={"x": 1})
        session.commit()
        return project, job.id
    finally:
        session.close()


def test_job_history_is_readable(client):
    user_id = _create_user(client)
    project, job_id = _project_with_job(client, user_id)
    assert client.get(f"/platform/jobs/{job_id}", headers=auth(user_id)).json()["status"] == "queued"
    assert len(client.get(f"/platform/projects/{project['id']}/jobs", headers=auth(user_id)).json()) == 1


def test_creating_arbitrary_jobs_and_sync_intent_are_gone(client):
    user_id = _create_user(client)
    project, _ = _project_with_job(client, user_id)
    for path, body in (("jobs", {"type": "custom", "input": {}}), ("intent", {"description": "a gym"})):
        r = client.post(f"/platform/projects/{project['id']}/{path}", json=body, headers=auth(user_id))
        assert r.status_code == 410 and r.json()["code"] == "endpoint_retired"


def test_job_access_denied_across_organizations(client):
    owner_id = _create_user(client, "owner4@example.com")
    stranger_id = _create_user(client, "stranger4@example.com")
    _, job_id = _project_with_job(client, owner_id, "Acme4")
    assert client.get(f"/platform/jobs/{job_id}", headers=auth(stranger_id)).status_code == 403


# ── Audit logs ───────────────────────────────────────────────────────
def test_audit_logs_for_organization_and_project(client):
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = client.post(
        f"/platform/organizations/{org['id']}/projects", json={"name": "Site"}, headers=auth(user_id)
    ).json()

    r = client.get(f"/platform/organizations/{org['id']}/audit-logs", headers=auth(user_id))
    assert r.status_code == 200
    actions = {log["action"] for log in r.json()}
    assert "organization.created" in actions
    assert "project.created" in actions

    r2 = client.get(f"/platform/projects/{project['id']}/audit-logs", headers=auth(user_id))
    assert r2.status_code == 200
    assert any(log["action"] == "project.created" for log in r2.json())
