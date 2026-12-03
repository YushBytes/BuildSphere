"""Platform API tests for Boom runs (src/platform/api/runs.py)."""
import os

import src.boom.stages.generate_stage as generate_stage_module
import src.boom.stages.intent_stage as intent_stage_module
from src.boom.models import BoomRun
from src.boom.workers.executor import RunExecutor
from src.platform.services.plugins import sync_registry

API_KEY = os.environ["API_KEY"]

VALID_MANIFEST = {
    "business_type": "gym", "business_name": "IronWorks", "plugins": ["google_auth"],
    "db_tables": [], "ui_components": [], "api_routes": [], "env_vars": [],
}


def auth(user_id: str) -> dict:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


def _patch_happy_path(monkeypatch):
    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))
    monkeypatch.setattr(generate_stage_module, "generate_project", lambda manifest, tags, **kwargs: {"files_generated": 0})


def _create_user(client, email="owner@example.com") -> str:
    r = client.post("/platform/users", json={"email": email, "name": "Owner"}, headers={"X-API-Key": API_KEY})
    return r.json()["id"]


def _create_org(client, user_id, name="Acme") -> dict:
    return client.post("/platform/organizations", json={"name": name}, headers=auth(user_id)).json()


def _create_project(client, user_id, org_id, name="Site") -> dict:
    return client.post(
        f"/platform/organizations/{org_id}/projects", json={"name": name}, headers=auth(user_id)
    ).json()


# ── Auth / authorization ─────────────────────────────────────────────────
def test_create_run_requires_api_key(client):
    r = client.post("/platform/projects/does-not-matter/runs", json={"description": "a gym app"})
    assert r.status_code == 401


def test_create_run_unauthorized_project_rejected(client, db):
    sync_registry(db)
    owner_id = _create_user(client, "owner@example.com")
    stranger_id = _create_user(client, "stranger@example.com")
    org = _create_org(client, owner_id)
    project = _create_project(client, owner_id, org["id"])

    r = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(stranger_id)
    )
    assert r.status_code == 403


def test_create_run_invalid_input_rejected(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    r = client.post(f"/platform/projects/{project['id']}/runs", json={"description": "  "}, headers=auth(user_id))
    assert r.status_code == 422  # min_length=1 after strip


def test_run_access_denied_across_projects(client, db):
    sync_registry(db)
    owner_id = _create_user(client, "owner2@example.com")
    stranger_id = _create_user(client, "stranger2@example.com")
    org = _create_org(client, owner_id, "Acme2")
    project = _create_project(client, owner_id, org["id"])

    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(owner_id)
    ).json()

    r = client.get(f"/platform/projects/{project['id']}/runs/{run['id']}", headers=auth(stranger_id))
    assert r.status_code == 403


# ── Create / list / get ──────────────────────────────────────────────────
def test_create_run_happy_path(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    r = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    )
    assert r.status_code == 201
    run = r.json()
    assert run["status"] == "pending"
    assert len(run["stages"]) == 4
    assert run["plan"]["stages"][0]["name"] == "intent"


def test_list_and_get_run(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    created = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    ).json()

    r_list = client.get(f"/platform/projects/{project['id']}/runs", headers=auth(user_id))
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    r_get = client.get(f"/platform/projects/{project['id']}/runs/{created['id']}", headers=auth(user_id))
    assert r_get.status_code == 200
    assert r_get.json()["id"] == created["id"]


def test_get_nonexistent_run_is_404(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    r = client.get(f"/platform/projects/{project['id']}/runs/does-not-exist", headers=auth(user_id))
    assert r.status_code == 404


# ── Idempotency via the API ──────────────────────────────────────────────
def test_create_run_idempotency_via_api(client, db):
    sync_registry(db)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    r1 = client.post(
        f"/platform/projects/{project['id']}/runs",
        json={"description": "a gym app", "idempotency_key": "abc"}, headers=auth(user_id),
    )
    r2 = client.post(
        f"/platform/projects/{project['id']}/runs",
        json={"description": "a gym app", "idempotency_key": "abc"}, headers=auth(user_id),
    )
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]

    r_list = client.get(f"/platform/projects/{project['id']}/runs", headers=auth(user_id))
    assert len(r_list.json()) == 1


# ── Cancel ────────────────────────────────────────────────────────────────
def test_cancel_run_via_api(client, db, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    ).json()

    r = client.post(f"/platform/projects/{project['id']}/runs/{run['id']}/cancel", headers=auth(user_id))
    assert r.status_code == 200
    assert r.json()["cancellation_requested_at"] is not None

    # Drive the run: the executor must honor the cancellation instead of executing stages.
    boom_run = db.get(BoomRun, run["id"])
    RunExecutor().run_to_completion(db, boom_run)

    r2 = client.get(f"/platform/projects/{project['id']}/runs/{run['id']}", headers=auth(user_id))
    assert r2.json()["status"] == "cancelled"


def test_cancel_terminal_run_returns_409(client, db, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    ).json()
    boom_run = db.get(BoomRun, run["id"])
    RunExecutor().run_to_completion(db, boom_run)

    r = client.post(f"/platform/projects/{project['id']}/runs/{run['id']}/cancel", headers=auth(user_id))
    assert r.status_code == 409


# ── Events stream ─────────────────────────────────────────────────────────
def test_events_stream_returns_full_persisted_history(client, db, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])

    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    ).json()
    boom_run = db.get(BoomRun, run["id"])
    RunExecutor().run_to_completion(db, boom_run)

    r = client.get(f"/platform/projects/{project['id']}/runs/{run['id']}/events", headers=auth(user_id))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    body = r.text
    assert "RUN_CREATED" in body
    assert "RUN_SUCCEEDED" in body
    assert "STREAM_END" in body
    # No secret-shaped keys ever appear in the stream.
    for forbidden in ("api_key", "secret", "password", "token"):
        assert forbidden not in body.lower()


def _event_seqs(body: str):
    return [int(line[4:]) for line in body.splitlines() if line.startswith("id: ")]


def _finished_run(client, db, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    user_id = _create_user(client)
    org = _create_org(client, user_id)
    project = _create_project(client, user_id, org["id"])
    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(user_id)
    ).json()
    RunExecutor().run_to_completion(db, db.get(BoomRun, run["id"]))
    return user_id, f"/platform/projects/{project['id']}/runs/{run['id']}/events"


def test_events_stream_resumes_after_cursor(client, db, monkeypatch):
    user_id, url = _finished_run(client, db, monkeypatch)
    full = [s for s in _event_seqs(client.get(url, headers=auth(user_id)).text)]
    persisted = full[:-1]  # last id line belongs to STREAM_END (repeats the last seq)
    cursor = persisted[2]

    resumed = client.get(f"{url}?after={cursor}", headers=auth(user_id)).text
    resumed_seqs = _event_seqs(resumed)[:-1]
    assert resumed_seqs == [s for s in persisted if s > cursor]
    assert "RUN_CREATED" not in resumed
    assert "STREAM_END" in resumed


def test_events_stream_honors_last_event_id_header(client, db, monkeypatch):
    user_id, url = _finished_run(client, db, monkeypatch)
    persisted = _event_seqs(client.get(url, headers=auth(user_id)).text)[:-1]
    cursor = persisted[-2]

    resumed = client.get(url, headers={**auth(user_id), "Last-Event-ID": str(cursor)}).text
    assert _event_seqs(resumed)[:-1] == [persisted[-1]]


def test_events_stream_rejects_negative_cursor(client, db, monkeypatch):
    user_id, url = _finished_run(client, db, monkeypatch)
    assert client.get(f"{url}?after=-1", headers=auth(user_id)).status_code == 422


def test_events_stream_denies_cross_project_access(client, db, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    owner_id = _create_user(client, "owner3@example.com")
    stranger_id = _create_user(client, "stranger3@example.com")
    org = _create_org(client, owner_id, "Acme3")
    project = _create_project(client, owner_id, org["id"])

    run = client.post(
        f"/platform/projects/{project['id']}/runs", json={"description": "a gym app"}, headers=auth(owner_id)
    ).json()

    r = client.get(f"/platform/projects/{project['id']}/runs/{run['id']}/events", headers=auth(stranger_id))
    assert r.status_code == 403
