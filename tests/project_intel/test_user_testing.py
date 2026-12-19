# ruff: noqa: F811
"""Authorization and target-policy tests, plus opt-in actual isolated AI journeys."""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.config import get_settings
from src.project_intel.testing_models import UserTestingSession
from src.sandbox.preview import PreviewRuntime
from src.sandbox.testing_contracts import Target
from src.sandbox.testing_contracts import TestPlan as BrowserTestPlan
from src.sandbox.testing_network import authorized_resource, fetch_authorized, public_address
from src.workflows.user_testing_api import _bounds, _plan_hash

from .test_private_preview import imported
from .test_workflow_api import auth, wired  # noqa: F401


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "::1",
        "224.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",
        "2002:7f00:1::",
    ],
)
def test_testing_rejects_nonpublic_and_translated_addresses(address):
    assert not public_address(address)


def test_website_grant_is_exact_and_credential_free(monkeypatch):
    target = {"url": "https://owned.example/", "allowed_paths": ["/", "/next"]}
    assert authorized_resource("https://owned.example/next", target) == ("owned.example", "/next")
    for url in [
        "http://owned.example/",
        "https://other.example/",
        "https://owned.example/private",
        "https://user:secret@owned.example/",
        "https://owned.example:8443/",
    ]:
        with pytest.raises(ValueError):
            authorized_resource(url, target)
    monkeypatch.setattr("socket.getaddrinfo", lambda *args, **kwargs: [(2, 1, 6, "", ("127.0.0.1", 443))])
    assert fetch_authorized("https://owned.example/", target) is None


def test_testing_scope_and_actions_require_explicit_approval():
    with pytest.raises(ValidationError):
        Target(kind="website", url="http://owned.example/", authorized=True, allowed_paths=["/"])
    with pytest.raises(ValidationError):
        Target(kind="website", url="https://owned.example/", authorized=False, allowed_paths=["/"])
    target = Target(kind="website", url="https://owned.example/", authorized=True, allowed_paths=["/"])
    plan = BrowserTestPlan.model_validate(
        {
            "persona": "A simulated first-time visitor",
            "task": "Read the application heading",
            "steps": [
                {
                    "title": "Submit data",
                    "action": "fill",
                    "role": "textbox",
                    "name": "Email",
                    "value": "test@example.com",
                    "assertion": "text_visible",
                    "expected": "Ready",
                }
            ],
        }
    )
    with pytest.raises(Exception) as denied:
        _bounds(plan, target)
    assert getattr(denied.value, "status_code", None) == 422


def test_testing_sessions_are_owner_scoped_and_plan_approval_is_bound(client, db, project, user, other_user):
    plan = {
        "persona": "A simulated first-time visitor",
        "task": "Read the application heading",
        "steps": [
            {
                "title": "Read the heading",
                "action": "assert",
                "role": "heading",
                "name": "Ready",
                "value": "",
                "assertion": "text_visible",
                "expected": "Ready",
            }
        ],
    }
    row = UserTestingSession(
        id=str(uuid4()),
        project_id=project.id,
        owner_id=user.id,
        status="review",
        goal="Read the heading",
        target={
            "kind": "website",
            "url": "https://owned.example/",
            "allowed_paths": ["/"],
            "authorized": True,
            "allow_disposable_mutations": False,
            "viewport": "desktop",
        },
        plan=plan,
        plan_hash=_plan_hash(plan),
        evidence=[],
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add(row)
    db.commit()
    root = f"/v1/projects/{project.id}/user-testing/sessions/{row.id}"
    assert client.get(root, headers=auth(user.id)).status_code == 200
    assert client.get(root, headers=auth(other_user.id)).status_code in {403, 404}
    denied = client.post(f"{root}/execute", headers=auth(user.id), json={"approve_plan": True, "plan_hash": "0" * 64})
    assert denied.status_code == 409
    edit = client.put(f"{root}/plan", headers=auth(user.id), json={**plan, "task": "Inspect the actual page heading"})
    assert edit.status_code == 200 and edit.json()["plan_hash"] != row.plan_hash


@pytest.mark.skipif(
    os.environ.get("BUILDSPHERE_USER_TEST_REAL") != "1", reason="requires actual gVisor and approved local AI"
)
def test_real_ai_private_journey_success_failure_and_grounding(
    client, wired, project, user, other_user, db, monkeypatch
):
    from .test_modern_preview import EXPRESS

    site = dict(EXPRESS)
    site["server.js"] = site["server.js"].replace(
        "</body>", "<script>console.log('Testing browser observation');</script></body>"
    )

    settings = get_settings()
    configured = replace(
        settings,
        sandbox_images={**settings.sandbox_images, "preview-modern": os.environ["BUILDSPHERE_PREVIEW_MODERN_IMAGE"]},
    )
    monkeypatch.setattr("src.sandbox.preview.get_settings", lambda: configured)
    monkeypatch.setattr(PreviewRuntime, "configured", classmethod(lambda cls: cls()))
    version = imported(client, project, user, site)
    preview = f"/v1/projects/{project.id}/preview"
    headers = auth(user.id)
    started = client.post(f"{preview}/runs", headers=headers, json={"version_id": version})
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    root = f"/v1/projects/{project.id}/user-testing"
    target = {
        "kind": "preview",
        "preview_run_id": run_id,
        "version_id": version,
        "authorized": True,
        "allow_disposable_mutations": True,
        "viewport": "mobile",
    }
    started_at = time.monotonic()
    try:
        wrong_run = client.post(
            f"{root}/plans",
            headers=headers,
            json={"target": {**target, "preview_run_id": str(uuid4())}, "goal": "Inspect this exact version only."},
        )
        assert wrong_run.status_code == 409
        wrong_version = client.post(
            f"{root}/plans",
            headers=headers,
            json={"target": {**target, "version_id": str(uuid4())}, "goal": "Inspect this exact version only."},
        )
        assert wrong_version.status_code == 404
        created = client.post(
            f"{root}/plans",
            headers=headers,
            json={"target": target, "goal": "A simulated visitor follows the Next page link."},
        )
        assert created.status_code == 202, created.text
        session_id = created.json()["id"]
        session = client.get(f"{root}/sessions/{session_id}", headers=headers).json()
        assert session["status"] == "review", session
        assert session["plan"]["persona"] and session["plan"]["steps"]
        assert session["evidence"][0]["accessibility"]["status"] == "collected"
        assert session["evidence"][0]["network"]
        assert any(
            "169.254.169.254" in item["url"] and item.get("blocked_reason") == "outside_authorized_scope"
            for item in session["evidence"][0]["network"]
        )
        assert any("Testing browser observation" in item["text"] for item in session["evidence"][0]["console"])
        assert session["evidence"][0]["accessibility"]["violations"]
        assert not PreviewRuntime().running(session_id)
        plan = {
            **session["plan"],
            "steps": [
                {
                    "title": "Open next page",
                    "action": "press",
                    "role": "link",
                    "name": "Next page",
                    "value": "Enter",
                    "assertion": "path_equals",
                    "expected": "/next",
                }
            ],
        }
        edited = client.put(f"{root}/sessions/{session_id}/plan", headers=headers, json=plan).json()
        execution = client.post(
            f"{root}/sessions/{session_id}/execute",
            headers=headers,
            json={"approve_plan": True, "plan_hash": edited["plan_hash"]},
        )
        assert execution.status_code == 202, execution.text
        measured = client.get(f"{root}/sessions/{session_id}", headers=headers).json()
        assert measured["status"] == "passed", measured
        assert measured["evidence"][-1]["assertion"] is True
        assert not PreviewRuntime().running(session_id) and PreviewRuntime().running(run_id)
        assert client.get(f"{root}/sessions/{session_id}", headers=auth(other_user.id)).status_code in {403, 404}
        screen = f"{root}/sessions/{session_id}/screens/E1"
        assert client.get(screen, headers=headers).content.startswith(b"\x89PNG\r\n\x1a\n")
        assert client.get(screen, headers=auth(other_user.id)).status_code in {403, 404}
        interpreted = client.post(f"{root}/sessions/{session_id}/interpret", headers=headers)
        assert interpreted.status_code == 200, interpreted.text
        ids = {item["id"] for item in measured["evidence"]}
        assert all(set(item["evidence_ids"]) <= ids for item in interpreted.json()["interpretation"]["findings"])

        failed = client.post(
            f"{root}/plans",
            headers=headers,
            json={
                "target": {**target, "viewport": "desktop"},
                "goal": "Inspect whether a deliberately missing heading can be found.",
            },
        )
        assert failed.status_code == 202, failed.text
        failure_id = failed.json()["id"]
        draft = client.get(f"{root}/sessions/{failure_id}", headers=headers).json()
        assert draft["status"] == "review", draft
        bad_plan = {
            **draft["plan"],
            "steps": [
                {
                    "title": "Check deliberately missing heading",
                    "action": "assert",
                    "role": "heading",
                    "name": "Missing test heading",
                    "value": "",
                    "assertion": "text_visible",
                    "expected": "Missing test heading",
                }
            ],
        }
        edited = client.put(f"{root}/sessions/{failure_id}/plan", headers=headers, json=bad_plan).json()
        client.post(
            f"{root}/sessions/{failure_id}/execute",
            headers=headers,
            json={"approve_plan": True, "plan_hash": edited["plan_hash"]},
        )
        measured = client.get(f"{root}/sessions/{failure_id}", headers=headers).json()
        assert measured["status"] == "failed" and measured["evidence"][-1]["assertion"] is False, measured
        assert measured["evidence"][-1]["error"] and not PreviewRuntime().running(failure_id)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(
                client.post,
                f"{root}/plans",
                headers=headers,
                json={"target": target, "goal": "Inspect this application before cancellation."},
            )
            cancellation_id = None
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                rows = client.get(f"{root}/sessions", headers=headers).json()["items"]
                candidate = next((item for item in rows if item["id"] not in {session_id, failure_id}), None)
                if candidate and PreviewRuntime().running(candidate["id"]):
                    cancellation_id = candidate["id"]
                    break
                time.sleep(0.2)
            assert cancellation_id, "The real cancellation browser never started"
            inspected = PreviewRuntime()._cli(["inspect", PreviewRuntime.name_for(cancellation_id)], timeout=5)
            assert inspected.returncode == 0
            isolated = json.loads(inspected.stdout)[0]
            limits = isolated["HostConfig"]
            assert limits["Runtime"] == "runsc" and limits["NetworkMode"] == "none"
            assert limits["ReadonlyRootfs"] and limits["Memory"] == 1024 * 1024 * 1024
            assert limits["PidsLimit"] == 256 and limits["NanoCpus"] == 1_000_000_000
            assert not limits.get("Binds") and not limits.get("PortBindings")
            assert "ALL" in limits["CapDrop"] and limits["AutoRemove"]
            assert isolated["Config"]["User"] == "65534:65534" and not limits["Privileged"]
            assert any(value.startswith("no-new-privileges") for value in limits["SecurityOpt"])
            cancelled = client.post(f"{root}/sessions/{cancellation_id}/cancel", headers=headers)
            assert cancelled.status_code == 200
            assert pending.result(timeout=40).status_code == 202
        cancelled = client.get(f"{root}/sessions/{cancellation_id}", headers=headers).json()
        assert cancelled["status"] == "cancelled", cancelled
        assert not PreviewRuntime().running(cancellation_id)
        destination = Path("outputs/phase11")
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "runtime.json").write_text(
            json.dumps(
                {
                    "successful_session": session_id,
                    "failed_session": failure_id,
                    "cancelled_session": cancellation_id,
                    "elapsed_seconds": round(time.monotonic() - started_at, 2),
                    "mobile_evidence": session["evidence"][0],
                    "failed_evidence": measured["evidence"][-1],
                    "ai_interpretation": interpreted.json()["interpretation"],
                    "cleanup_confirmed": True,
                    "browser_runtime": {
                        key: limits.get(key)
                        for key in [
                            "Runtime",
                            "NetworkMode",
                            "ReadonlyRootfs",
                            "Memory",
                            "PidsLimit",
                            "NanoCpus",
                            "CapDrop",
                            "AutoRemove",
                        ]
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    finally:
        client.post(f"{preview}/runs/{run_id}/stop", headers=headers, json={"version_id": version})
