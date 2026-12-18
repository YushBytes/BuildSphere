# ruff: noqa: F811
"""Private preview contracts and opt-in real gVisor execution."""

import json
import os
import time
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.config import get_settings
from src.platform.models import MembershipRole
from src.platform.repositories import organizations
from src.project_intel.preview import passive_document
from src.sandbox import preview as preview_runtime
from src.sandbox.preview import PreviewRuntime
from tests.project_intel.fixtures import make_zip

from .test_workflow_api import _run, _upload, auth, wired  # noqa: F401

STATIC = {"index.html": "<main><h1>Garden catalog</h1><script>document.body.textContent='injected'</script></main>"}
WSGI = {
    "app.py": """
import json
import os
import sqlite3

def app(environ, start_response):
    connection = sqlite3.connect(os.environ["BUILDSPHERE_SQLITE_PATH"])
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS visits (record INTEGER)")
        connection.execute("INSERT INTO visits VALUES (1)")
        count = connection.execute("SELECT count(*) FROM visits").fetchone()[0]
    connection.close()
    start_response("200 OK", [("Content-Type", "application/json")])
    payload = {"visits": count, "uid": os.getuid(), "socket_present": os.path.exists("/var/run/docker.sock")}
    return [json.dumps(payload).encode()]
"""
}


def imported(client, project, user, files):
    result, document = _run(client, project, user, _upload(client, project, user, make_zip(files)))
    assert result == "completed", document
    return document["snapshot_id"]


def test_preview_refuses_unavailable_isolation_and_reports_only_environment_names(
    client, wired, project, user, other_user
):
    version = imported(client, project, user, WSGI)
    root = f"/v1/projects/{project.id}/preview"
    response = client.get(f"{root}/versions/{version}", headers=auth(user.id))
    assert response.status_code == 200, response.text
    assert response.json()["stack"] == "python"
    assert response.json()["environment"] == [{"name": "BUILDSPHERE_SQLITE_PATH", "disposable_default": True}]
    assert client.get(f"{root}/versions/{version}", headers=auth(other_user.id)).status_code in {403, 404}
    with patch(
        "src.sandbox.preview.get_settings",
        return_value=replace(get_settings(), sandbox_backend="docker", sandbox_isolation="standard"),
    ):
        result = client.post(f"{root}/runs", json={"version_id": version}, headers=auth(user.id))
        assert result.status_code == 503
    denied = client.post(
        f"{root}/runs/{uuid4()}/observe",
        json={"version_id": version, "path": "http://invalid.test"},
        headers=auth(user.id),
    )
    assert denied.status_code == 422


def test_live_document_projection_keeps_content_without_browser_capabilities():
    rendered = passive_document(
        "text/html",
        b'<h1 onclick="x">Catalog</h1><img src="https://invalid.test/a"><script>alert(1)</script>'
        b'<a href="https://invalid.test/">See items</a><style>h1{color:green}</style>',
    )
    assert rendered == "<h1>Catalog</h1>See items<style>h1{color:green}</style>"


@pytest.mark.skipif(os.environ.get("BUILDSPHERE_PREVIEW_REAL") != "1", reason="requires the real hardened CI runtime")
@pytest.mark.parametrize("files,stack", [(STATIC, "static"), (WSGI, "python")])
def test_imported_private_preview_over_real_runsc(
    client, wired, project, user, other_user, db, monkeypatch, files, stack
):
    monkeypatch.setattr(PreviewRuntime, "configured", classmethod(lambda cls: cls()))
    version = imported(client, project, user, files)
    root = f"/v1/projects/{project.id}/preview"
    headers = auth(user.id)
    data = {"version_id": version}
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    plan = client.get(f"{root}/versions/{version}", headers=headers).json()
    assert plan["runtime"]["available"] and plan["stack"] == stack and not plan["blockers"], plan
    started = client.post(f"{root}/runs", json=data, headers=headers)
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    adapter = PreviewRuntime()
    try:
        current = client.get(f"{root}/runs/current", headers=headers).json()
        assert current["stage"] == "running" and current["health_status"] == 200, current
        inspected = adapter._cli(["inspect", adapter.name_for(run_id)])
        container = json.loads(inspected.stdout)[0]
        config = container["HostConfig"]
        assert config["Runtime"] == "runsc" and config["NetworkMode"] == "none"
        assert config["ReadonlyRootfs"] and config["Memory"] == 256 * 1024**2 and config["PidsLimit"] == 64
        assert not config["Privileged"] and not config["PortBindings"] and not config["Binds"]
        assert client.get(f"{root}/runs/current", headers=auth(other_user.id)).status_code == 404
        observe = f"{root}/runs/{run_id}/observe"
        assert client.post(observe, json=data, headers=auth(other_user.id)).status_code == 404
        assert client.post(observe, json={"version_id": str(uuid4())}, headers=headers).status_code == 404
        first = client.post(observe, json=data, headers=headers)
        assert first.status_code == 200, first.text
        assert first.headers["cache-control"] == "private, no-store"
        if stack == "static":
            assert first.json()["document"] == "<main><h1>Garden catalog</h1></main>"
        else:
            assert '"uid": 65534' in first.json()["document"] and '"socket_present": false' in first.json()["document"]
            second = client.post(observe, json=data, headers=headers).json()
            assert second["document"] != first.json()["document"]
        logs = client.get(f"{root}/runs/{run_id}/logs", headers=headers)
        assert logs.status_code == 200 and logs.json()["text"]
        stopped = client.post(f"{root}/runs/{run_id}/stop", json=data, headers=headers)
        assert stopped.json()["stage"] == "stopped"
        assert not adapter.running(run_id)
        assert client.post(observe, json=data, headers=headers).status_code == 409
        restarted = client.post(f"{root}/runs", json=data, headers=headers)
        assert restarted.status_code == 202 and restarted.json()["id"] != run_id
        restart_id = restarted.json()["id"]
        try:
            replay = client.post(f"{root}/runs/{restart_id}/observe", json=data, headers=headers)
            assert replay.status_code == 200 and replay.json()["document"] == first.json()["document"]
        finally:
            adapter.remove_preview(restart_id)
    finally:
        adapter.remove_preview(run_id)


@pytest.mark.skipif(os.environ.get("BUILDSPHERE_PREVIEW_REAL") != "1", reason="requires the real hardened CI runtime")
def test_failed_start_recovers_and_container_deadline_cleans_up(client, wired, project, user, monkeypatch):
    monkeypatch.setattr(PreviewRuntime, "configured", classmethod(lambda cls: cls()))
    broken = imported(
        client,
        project,
        user,
        {"app.py": "raise RuntimeError('controlled startup failure')\ndef app(e, s): return []\n"},
    )
    recovered = imported(client, project, user, STATIC)
    root = f"/v1/projects/{project.id}/preview"
    headers = auth(user.id)
    first = client.post(f"{root}/runs", json={"version_id": broken}, headers=headers)
    assert first.status_code == 202, first.text
    failed = client.get(f"{root}/runs/current", headers=headers).json()
    assert failed["stage"] == "failed" and failed["health_status"] is None, failed
    adapter = PreviewRuntime()
    assert not adapter.running(failed["id"])
    monkeypatch.setattr(preview_runtime, "TTL_SECONDS", 6)
    began = time.monotonic()
    second = client.post(f"{root}/runs", json={"version_id": recovered}, headers=headers)
    assert second.status_code == 202, second.text
    run_id = second.json()["id"]
    try:
        result = client.get(f"{root}/runs/current", headers=headers).json()
        assert result["stage"] == "running", result
        deadline = time.monotonic() + 12
        while adapter.running(run_id) and time.monotonic() < deadline:
            time.sleep(0.25)
        assert not adapter.running(run_id)
        assert client.get(f"{root}/runs/current", headers=headers).json()["stage"] == "failed"
        print(f"Verified daemon deadline removed preview after {time.monotonic() - began:.2f} seconds.", flush=True)
    finally:
        adapter.remove_preview(run_id)
