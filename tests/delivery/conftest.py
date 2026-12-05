"""
Delivery Platform fixtures: a verified revision (a workspace edit verified by Quality Guardian with the harness
emulator), deterministic fake repository/deployment providers (file-backed, never a live service) and helpers
that drive the three delivery workflows through the API. Nothing contacts GitHub or a deployment platform.
"""

import uuid
from typing import Any

import pytest

from src.delivery.fakes import FakeRepositoryProvider
from src.platform.database import get_session_factory
from src.sandbox import workspace as workspaces
from tests.quality.conftest import (  # noqa: F401
    HarnessEmulator,
    auth,
    client,
    db,
    emulator,
    junit,
    make_snapshot,
    organization,
    other_user,
    project,
    registry,
    sandbox_env,
    user,
    wired,
)
from tests.recovery.conftest import drive_all  # noqa: F401

REPO = {
    "app/__init__.py": "",
    "app/core.py": "def add(a, b):\n    return a + b\n",
    "tests/test_core.py": "from app.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "README.md": "# demo\n",
}
CHANGE = {
    "app/core.py": "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n",
    "app/extra.py": "VALUE = 1\n",
}


@pytest.fixture()
def delivery(sandbox_env, emulator):  # noqa: F811
    """Fake providers and the development secret provider (both refused in production)."""
    sandbox_env(DELIVERY_FAKE_PROVIDERS="true", DELIVERY_SECRET_PROVIDER="dev_env")
    return emulator


def base(project_obj) -> str:
    return f"/v1/projects/{project_obj.id}/delivery"


def qbase(project_obj) -> str:
    return f"/v1/projects/{project_obj.id}/quality"


def unique_repo() -> tuple[str, str]:
    return "acme", f"svc-{uuid.uuid4().hex[:10]}"


def verified_revision(db_session, proj, changes: dict[str, str | None], files: dict[str, str] | None = None):
    """A snapshot of `files` (REPO) and a workspace revision with `changes` applied (None deletes)."""
    snap = make_snapshot(db_session, proj, files or REPO)
    db_session.commit()
    ws = workspaces.create_from_snapshot(
        db_session, organization_id=proj.organization_id, project_id=proj.id, snapshot_id=snap.id, actor_id=None
    )
    for path, content in changes.items():
        if content is None:
            workspaces.delete_file(db_session, ws, path)
        else:
            workspaces.write_file(db_session, ws, path, content.encode())
    db_session.commit()
    return snap, ws.id, ws.revision_sha256


def quality_on_workspace(client, project, user, ws_id: str, revision: str, profile: str = "quick") -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    from tests.quality.conftest import drive

    r = client.post(
        f"{qbase(project)}/runs",
        json={"workspace_id": ws_id, "workspace_revision": revision, "profile": profile},
        headers=auth(user.id),
    )
    assert r.status_code == 202, r.text
    run = r.json()
    if drive(registry(), run["run_id"]) == "awaiting_approval":
        plan = client.get(f"{qbase(project)}/runs/{run['id']}/plan", headers=auth(user.id)).json()
        a = client.post(
            f"{qbase(project)}/runs/{run['id']}/approval",
            headers=auth(user.id),
            json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
        )
        assert a.status_code == 200, a.text
        drive(registry(), run["run_id"])
    return client.get(f"{qbase(project)}/runs/{run['id']}", headers=auth(user.id)).json()


def put_policy(client, project, user, repo_full: str, **overrides) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    doc = {
        "allowed_repositories": [repo_full],
        "required_quality_profile": "quick",
        "allowed_targets": ["fake-dev", "fake-prod", "fake-bad", "fake-blind"],
        "allowed_environments": ["dev", "production", "staging", "dev-bad", "dev-blind"],
        **overrides,
    }
    r = client.put(f"{base(project)}/policies", json={"document": doc}, headers=auth(user.id))
    assert r.status_code == 201, r.text
    return r.json()


def connect(client, project, user, owner: str, name: str, snapshot_id: str) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(
        f"{base(project)}/repositories",
        json={"provider": "fake", "owner": owner, "name": name, "seed_snapshot_id": snapshot_id},
        headers=auth(user.id),
    )
    assert r.status_code == 201, r.text
    return r.json()


def get_case(client, project, user, case_id: str) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.get(f"{base(project)}/cases/{case_id}", headers=auth(user.id))
    assert r.status_code == 200, r.text
    return r.json()


def open_case(client, project, user, body: dict[str, Any]) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(f"{base(project)}/cases", json=body, headers=auth(user.id))
    assert r.status_code == 202, r.text
    case = r.json()
    drive_all(registry(), case["validation_run_id"])
    return get_case(client, project, user, case["id"])


def approve_changeset(client, project, user, case: dict[str, Any], decision: str = "approved") -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(
        f"{base(project)}/cases/{case['id']}/approval",
        json={"decision": decision, "changeset_sha256": case["changeset_sha256"]},
        headers=auth(user.id),
    )
    assert r.status_code == 200, r.text
    drive_all(registry(), case["validation_run_id"])
    return get_case(client, project, user, case["id"])


def setup_delivery(client, db_session, project, user, changes: dict[str, str | None] | None = None, **policy):  # noqa: F811 — explicit parameters, not fixtures
    """Snapshot -> verified workspace revision -> PASS quality run -> fake repository seeded from the snapshot."""
    snap, ws_id, revision = verified_revision(db_session, project, CHANGE if changes is None else changes)
    q = quality_on_workspace(client, project, user, ws_id, revision)
    owner, name = unique_repo()
    repo = connect(client, project, user, owner, name, snap.id)
    put_policy(client, project, user, repo["full_name"], **policy)
    return {
        "snapshot": snap,
        "workspace_id": ws_id,
        "revision": revision,
        "quality": q,
        "repo": repo,
        "owner": owner,
        "name": name,
    }


def pushed_case(client, db_session, project, user, **kw) -> tuple[dict[str, Any], dict[str, Any]]:  # noqa: F811 — explicit parameters, not fixtures
    ctx = setup_delivery(client, db_session, project, user, **kw)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    assert case["state"] == "AWAITING_APPROVAL", case
    case = approve_changeset(client, project, user, case)
    assert case["state"] == "PUSHED", case
    return ctx, case


def released(client, project, user, case: dict[str, Any]) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(f"{base(project)}/cases/{case['id']}/releases", json={}, headers=auth(user.id))
    assert r.status_code == 202, r.text
    rel = r.json()
    drive_all(registry(), rel["build_run_id"])
    return client.get(f"{base(project)}/releases/{rel['id']}", headers=auth(user.id)).json()


def target_env(  # noqa: F811 — explicit parameters, not fixtures
    client,  # noqa: F811
    project,  # noqa: F811
    user,  # noqa: F811
    *,
    target: str,
    env: str,
    kind: str = "development",
    fake: dict | None = None,
    requires_approval: bool = False,
    deployers: str = "members",
    rollback: str = "manual",
    health_url: str | None = None,
    allowed_hosts: list[str] | None = None,
) -> dict[str, Any]:
    t = client.post(
        f"{base(project)}/targets",
        headers=auth(user.id),
        json={
            "name": target,
            "provider": "fake",
            "config": {"fake": fake or {}},
            "allowed_hosts": allowed_hosts or [],
            "health_url": health_url,
        },
    )
    assert t.status_code == 201, t.text
    e = client.post(
        f"{base(project)}/environments",
        headers=auth(user.id),
        json={
            "name": env,
            "kind": kind,
            "target_id": t.json()["id"],
            "requires_approval": requires_approval,
            "deployers": deployers,
            "rollback": rollback,
        },
    )
    assert e.status_code == 201, e.text
    return {"target": t.json(), "environment": e.json()}


def deploy(client, project, user, case_id: str, release_id: str, environment_id: str, *, drive: bool = True):  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(
        f"{base(project)}/cases/{case_id}/deployments",
        headers=auth(user.id),
        json={"release_id": release_id, "environment_id": environment_id},
    )
    if r.status_code != 202:
        return r
    d = r.json()
    if drive:
        drive_all(registry(), d["run_id"])
    return client.get(f"{base(project)}/deployments/{d['id']}", headers=auth(user.id))


def fake_repo() -> FakeRepositoryProvider:
    return FakeRepositoryProvider()


def session():
    return get_session_factory()()
