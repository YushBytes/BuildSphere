# ruff: noqa: F811
"""Actual HTTP assertions, bounded contract discovery and opt-in hardened workflows."""

import base64
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import update

from src.config import get_settings
from src.platform.database import get_session_factory
from src.platform.secrets import service as secrets
from src.platform.secrets.stores import MemorySecretStore
from src.project_intel.backend_testing_models import BackendTestingRun
from src.sandbox.backend_contracts import Plan, Target, resource_allowed, validate_plan
from src.sandbox.backend_discovery import openapi
from src.sandbox.backend_validation import assert_response, bindings, bounded_schema, response_schema
from src.sandbox.preview import PreviewRuntime

from .backend_fixture import SOURCE, SPEC, assertion, step
from .test_private_preview import imported
from .test_workflow_api import auth, wired  # noqa: F401


def test_contract_discovery_schema_and_non_status_assertions():
    spec = openapi(json.dumps(SPEC))
    assert spec["endpoints"][0]["schemas"]["200"]["required"] == ["status", "service"]
    request = Plan.model_validate({"title": "Verify actual response", "steps": [step()]}).steps[0]
    result = assert_response(request, {"status": 200}, {"status": "broken"}, '{"status":"broken"}', 1)
    assert result[0]["passed"] is True and result[1]["passed"] is False
    assert bindings("/items/{{1.id}}", [{"id": 12}]) == "/items/12"
    assert resource_allowed("/items/12", ["/items/{id}"])
    assert not resource_allowed("/items/12/extra", ["/items/{id}"])
    with pytest.raises(ValueError):
        bindings("/items/{{1.id}}", [{"id": "../../secret"}])


def test_openapi_response_contract_precedence_including_empty_exact_schema():
    operation = {"schemas": {"200": {}, "2XX": {"type": "object"}, "default": {"type": "string"}}}
    assert response_schema(operation, 200) == {}
    assert response_schema(operation, 201) == {"type": "object"}
    assert response_schema(operation, 404) == {"type": "string"}
    assert response_schema(None, 200) is None


@pytest.mark.parametrize(
    "schema", [{"$ref": "https://169.254.169.254/schema"}, {"pattern": "(a+)+$"}, {"allOf": [{}, {}]}]
)
def test_unsupported_schema_features_fail_closed(schema):
    with pytest.raises(ValueError):
        bounded_schema(schema)


def test_specification_references_do_not_grant_network_authority():
    with pytest.raises(ValueError):
        openapi(json.dumps({"openapi": "3.1.0", "paths": {"/": {"get": {"$ref": "https://private.example/spec"}}}}))
    with pytest.raises(ValueError):
        openapi("openapi: 3.1.0\npaths: &cycle\n  /: *cycle")
    target = Target(
        kind="external",
        url="https://owned.example",
        authorized=True,
        allowed_paths=["/health"],
        allowed_methods=["GET"],
    )
    with pytest.raises(ValueError):
        validate_plan(Plan.model_validate({"title": "Outside approved scope", "steps": [step(path="/admin")]}), target)
    with pytest.raises(ValueError):
        validate_plan(Plan.model_validate({"title": "Unapproved mutation", "steps": [step(method="POST")]}), target)


def test_invalid_json_cannot_pass_an_absent_field_or_schema_assertion():
    plan = Plan.model_validate(
        {"title": "Refuse malformed JSON responses", "steps": [step(checks=[assertion("json_absent", "/secret")])]}
    )
    outcome = assert_response(plan.steps[0], {"status": 200, "json_valid": False}, None, "not json", 1)
    assert outcome[0]["passed"] and outcome[1]["passed"] is False


def test_project_members_cannot_send_admin_test_credentials(client, db, project, user, other_user, monkeypatch):
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations

    store = MemorySecretStore()
    monkeypatch.setattr("src.platform.secrets.service.get_store", lambda: store)
    secret = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=None,
        name="ADMIN_TEST_TOKEN",
        purpose="other",
        value="disposable-owner-credential",
        user_id=user.id,
    )
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    response = client.post(
        f"/v1/projects/{project.id}/backend-testing/runs",
        headers=auth(other_user.id),
        json={
            "goal": "Do not expose an administrator test credential",
            "target": {
                "kind": "external",
                "url": "https://owned.example",
                "authorized": True,
                "allowed_paths": ["/health"],
                "allowed_methods": ["GET"],
                "credentials": {"primary": "secret:" + secret.id},
            },
            "plan": {"title": "Review credential use boundary", "steps": [step(identity="primary")]},
        },
    )
    assert response.status_code == 403


def test_backend_api_owner_hash_scope_and_cancellation(client, db, project, user, other_user, monkeypatch):
    root = f"/v1/projects/{project.id}/backend-testing"
    target = {
        "kind": "external",
        "url": "https://owned.example",
        "authorized": True,
        "allowed_paths": ["/health"],
        "allowed_methods": ["GET"],
    }
    created = client.post(
        f"{root}/runs",
        headers=auth(user.id),
        json={
            "goal": "Check the actual health contract",
            "target": target,
            "plan": {"title": "Verify health response", "steps": [step()]},
        },
    )
    assert created.status_code == 202, created.text
    row = created.json()
    assert client.get(f"{root}/runs/{row['id']}", headers=auth(other_user.id)).status_code in {403, 404}
    assert (
        client.post(
            f"{root}/runs/{row['id']}/execute",
            headers=auth(user.id),
            json={"approve_plan": True, "plan_hash": "0" * 64},
        ).status_code
        == 409
    )
    denied = client.post(
        f"{root}/runs/{row['id']}/execute",
        headers=auth(user.id),
        json={"approve_plan": True, "plan_hash": row["plan_hash"], "repeats": 2, "approve_load": True},
    )
    assert denied.status_code == 422
    # Controlled transport stub: this is an API assertion unit test, not real external verification.
    monkeypatch.setattr(
        "src.workflows.backend_testing_api.request_authorized",
        lambda *a, **k: {"status": 200, "headers": {}, "body": base64.b64encode(b'{"status":"broken"}').decode()},
    )
    run = client.post(
        f"{root}/runs/{row['id']}/execute",
        headers=auth(user.id),
        json={"approve_plan": True, "plan_hash": row["plan_hash"]},
    )
    assert run.status_code == 202
    measured = client.get(f"{root}/runs/{row['id']}", headers=auth(user.id)).json()
    assert measured["status"] == "failed" and not measured["evidence"][0]["assertions"][1]["passed"]
    assert client.get(f"{root}/runs/{row['id']}/evidence/H1", headers=auth(other_user.id)).status_code in {403, 404}
    assert client.get(f"{root}/runs/{row['id']}/evidence/H1", headers=auth(user.id)).status_code == 200


def test_ai_review_only_offers_operations_with_effective_authorization(client, project, user, monkeypatch):
    from src.llm.base import LLMResponse

    def complete(self, request):
        from jsonschema import Draft202012Validator

        context = json.loads(request.prompt)
        assert context["approved_methods"] == ["GET"]
        assert [(e["method"], e["path"]) for e in context["observed_source_or_declared_operations"]] == [
            ("GET", "/health")
        ]
        assert request.json_schema["$defs"]["Step"]["properties"]["method"]["enum"] == ["GET"]
        plan = {"title": "Verify health contract", "steps": [step()]}
        validator = Draft202012Validator(request.json_schema)
        assert validator.is_valid(plan)
        plan["steps"][0]["assertions"] = [assertion("body_contains", "", None)]
        assert not validator.is_valid(plan)
        return LLMResponse(
            text=json.dumps({"title": "Verify health contract", "steps": [step()]}),
            provider="unit-double",
            model="unit-double",
        )

    monkeypatch.setattr("src.workflows.backend_testing_api.OllamaClient.complete", complete)
    root = f"/v1/projects/{project.id}/backend-testing"
    response = client.post(
        root + "/runs",
        headers=auth(user.id),
        json={
            "goal": "Verify the approved read-only health contract",
            "target": {
                "kind": "external",
                "url": "https://owned.example",
                "authorized": True,
                "allowed_paths": ["/health", "/items"],
                "allowed_methods": ["GET", "POST"],
            },
            "specification": json.dumps(SPEC),
            "specification_authorized": True,
        },
    )
    assert response.status_code == 202, response.text
    run = client.get(root + f"/runs/{response.json()['id']}", headers=auth(user.id)).json()
    assert run["status"] == "review", run
    assert run["evidence"] == []


def test_cancellation_committed_during_request_survives_worker_finalization(client, project, user, monkeypatch):
    root = f"/v1/projects/{project.id}/backend-testing"
    row = client.post(
        f"{root}/runs",
        headers=auth(user.id),
        json={
            "goal": "Cancel an in-flight controlled request",
            "target": {
                "kind": "external",
                "url": "https://owned.example",
                "authorized": True,
                "allowed_paths": ["/health"],
                "allowed_methods": ["GET"],
            },
            "plan": {"title": "Cancellation regression scenario", "steps": [step()]},
        },
    ).json()

    def cancelled_transport(*args, **kwargs):
        # A separate transaction represents cancellation while a request is in flight.
        # No external HTTP request occurs in this deterministic concurrency regression.
        with get_session_factory()() as session:
            session.execute(
                update(BackendTestingRun).where(BackendTestingRun.id == row["id"]).values(status="cancelling")
            )
            session.commit()
        return {"status": 200, "headers": {}, "body": base64.b64encode(b'{"status":"ok"}').decode()}

    monkeypatch.setattr("src.workflows.backend_testing_api.request_authorized", cancelled_transport)
    response = client.post(
        f"{root}/runs/{row['id']}/execute",
        headers=auth(user.id),
        json={"approve_plan": True, "plan_hash": row["plan_hash"]},
    )
    assert response.status_code == 202
    final = client.get(f"{root}/runs/{row['id']}", headers=auth(user.id)).json()
    assert final["status"] == "cancelled", final
    with get_session_factory()() as session:
        assert session.get(BackendTestingRun, row["id"]).slot is None


@pytest.mark.parametrize("expanded", [False, True])
def test_diagnostics_keep_the_failure_after_earlier_requests_fill_context(
    client, db, project, user, monkeypatch, expanded
):
    from src.llm.base import LLMResponse

    root = f"/v1/projects/{project.id}/backend-testing"
    path = "/health" + ("x" * 248 if expanded else "")
    expected = "ok" * 200 if expanded else "ok"
    created = client.post(
        f"{root}/runs",
        headers=auth(user.id),
        json={
            "goal": "Inspect the last request in a bounded workflow",
            "target": {
                "kind": "external",
                "url": "https://owned.example",
                "authorized": True,
                "allowed_paths": [path],
                "allowed_methods": ["GET"],
            },
            "plan": {"title": "Review bounded diagnostic context", "steps": [step(path=path)]},
        },
    )
    assert created.status_code == 202
    run_id = created.json()["id"]
    # Synthetic retained records test context selection only; no external HTTP
    # or real AI execution is claimed by this deterministic regression test.
    records = [
        {
            "id": f"H{index}",
            "method": "GET",
            "path": path,
            "status": 200,
            "passed": index != 12,
            "assertions": [
                {
                    "kind": "json_equals",
                    "pointer": "/status",
                    "expected": expected,
                    "actual": "broken" if index == 12 else expected,
                    "passed": index != 12,
                }
            ],
        }
        for index in range(1, 13)
    ]
    db.execute(
        update(BackendTestingRun).where(BackendTestingRun.id == run_id).values(status="failed", evidence=records)
    )
    db.commit()
    supplied = []

    def complete(self, request):
        supplied.append(json.loads(request.prompt))
        ids = [record["id"] for record in supplied[-1]["measured"]]
        assert len(request.prompt.encode()) <= 4400
        assert request.json_schema["$defs"]["Recommendation"]["properties"]["evidence_ids"]["items"]["enum"] == ids
        assert ids[-1] == "H12"
        assert len(ids) < 10 if expanded else ids == [f"H{index}" for index in range(3, 13)]
        return LLMResponse(
            text=json.dumps(
                {
                    "findings": [
                        {
                            "observation": "The final request failed its expected JSON value check.",
                            "recommendation": "Inspect the response status field before repeating this test.",
                            "evidence_ids": ["H12"],
                        }
                    ]
                }
            ),
            provider="explicit-unit-test-double",
            model="context-selection-test",
        )

    monkeypatch.setattr("src.workflows.backend_testing_api.OllamaClient.complete", complete)
    response = client.post(f"{root}/runs/{run_id}/interpret", headers=auth(user.id))
    assert response.status_code == 200, response.text
    assert supplied[0]["total_measured_requests"] == 12
    assert supplied[0]["measured"][-1]["id"] == "H12" and supplied[0]["measured"][-1]["passed"] is False
    assert response.json()["interpretation"]["evidence_ids_supplied"] == [
        record["id"] for record in supplied[0]["measured"]
    ]


@pytest.mark.skipif(
    os.environ.get("BUILDSPHERE_BACKEND_TEST_REAL") != "1",
    reason="requires actual gVisor preview and approved local model",
)
def test_real_backend_workflows_contracts_regression_ai_load_and_cleanup(
    client, wired, db, project, user, other_user, monkeypatch
):
    settings = get_settings()
    configured = replace(
        settings,
        sandbox_images={**settings.sandbox_images, "preview-modern": os.environ["BUILDSPHERE_PREVIEW_MODERN_IMAGE"]},
    )
    monkeypatch.setattr("src.sandbox.preview.get_settings", lambda: configured)
    monkeypatch.setattr(PreviewRuntime, "configured", classmethod(lambda cls: cls()))
    store = MemorySecretStore()
    monkeypatch.setattr("src.platform.secrets.service.get_store", lambda: store)
    profiles = {}
    for alias in ["primary", "other"]:
        secret = secrets.create(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            environment_id=None,
            name="BACKEND_" + alias.upper(),
            purpose="other",
            value="disposable-" + alias + "-token",
            user_id=user.id,
        )
        db.commit()
        profiles[alias] = "secret:" + secret.id
    version = imported(client, project, user, SOURCE)
    preview = f"/v1/projects/{project.id}/preview"
    started = client.post(f"{preview}/runs", headers=auth(user.id), json={"version_id": version})
    assert started.status_code == 202, started.text
    preview_id = started.json()["id"]
    running = client.get(f"{preview}/runs/current", headers=auth(user.id)).json()
    assert running["stage"] == "running", running
    root = f"/v1/projects/{project.id}/backend-testing"
    headers = auth(user.id)
    target = {
        "kind": "preview",
        "authorized": True,
        "version_id": version,
        "preview_run_id": preview_id,
        "allowed_paths": ["/health", "/items", "/items/{id}", "/protected", "/control", "/slow"],
        "allowed_methods": ["GET", "POST"],
        "disposable_mutations": True,
        "load_approved": True,
        "credentials": profiles,
    }
    receipts = []

    def create(plan=None, goal="Read health status with a JSON equality assertion"):
        response = client.post(
            f"{root}/runs",
            headers=headers,
            json={
                "target": target,
                "goal": goal,
                "specification": json.dumps(SPEC),
                "specification_authorized": True,
                **({"plan": plan} if plan else {}),
            },
        )
        assert response.status_code == 202, response.text
        row = client.get(f"{root}/runs/{response.json()['id']}", headers=headers).json()
        assert row["status"] == "review", row
        return row

    def execute(row, **extra):
        response = client.post(
            f"{root}/runs/{row['id']}/execute",
            headers=headers,
            json={"approve_plan": True, "plan_hash": row["plan_hash"], **extra},
        )
        assert response.status_code == 202, response.text
        measured = client.get(f"{root}/runs/{row['id']}", headers=headers).json()
        receipts.append(measured)
        return measured

    try:
        generated = create()
        assert generated["proposal"]["provider"] == "ollama" and generated["discovery"]["endpoints"]
        health_plan = {"title": "Verify immutable health response contract", "steps": [step()]}
        edited = client.put(f"{root}/runs/{generated['id']}/plan", headers=headers, json=health_plan).json()
        healthy = execute(edited)
        assert healthy["status"] == "passed", healthy
        workflow = {
            "title": "Create, observe and fence a disposable item",
            "steps": [
                step(
                    "Create an item",
                    "POST",
                    "/items",
                    "primary",
                    {"name": "orchid"},
                    201,
                    [assertion("json_present", "/id"), assertion("json_equals", "/name", "orchid")],
                    "persistence",
                ),
                step(
                    "Read persisted item",
                    "GET",
                    "/items/{{1.id}}",
                    "primary",
                    checks=[assertion("json_equals", "/name", "orchid")],
                    category="persistence",
                ),
                step(
                    "Refuse other owner",
                    "GET",
                    "/items/{{1.id}}",
                    "other",
                    status=403,
                    checks=[assertion("json_equals", "/error", "forbidden")],
                    category="ownership",
                ),
                step(
                    "Refuse anonymous access",
                    "GET",
                    "/protected",
                    status=401,
                    checks=[assertion("json_equals", "/error", "unauthorized")],
                    category="authentication",
                ),
                step(
                    "Refuse invalid credential",
                    "GET",
                    "/protected",
                    "invalid",
                    status=401,
                    checks=[assertion("json_equals", "/error", "unauthorized")],
                    category="authentication",
                ),
                step(
                    "Reject invalid input",
                    "POST",
                    "/items",
                    "primary",
                    {"name": ""},
                    422,
                    [assertion("json_equals", "/error", "invalid_name")],
                    "invalid_input",
                ),
                step(
                    "Report a missing item",
                    "GET",
                    "/items/99999",
                    "primary",
                    status=404,
                    checks=[assertion("json_equals", "/error", "not_found")],
                    category="edge_case",
                ),
                step(
                    "Redact an echoed credential",
                    "GET",
                    "/protected",
                    "primary",
                    checks=[assertion("json_equals", "/owner", "primary")],
                    category="security",
                ),
            ],
        }
        measured = execute(create(workflow))
        assert measured["status"] == "passed", measured
        assert "disposable-primary-token" not in json.dumps(measured)
        assert measured["evidence"][0]["declared_request_schema_valid"] is True
        assert any(check["kind"] == "openapi_schema" for check in measured["evidence"][0]["assertions"])
        assert client.get(f"{root}/runs/{measured['id']}", headers=auth(other_user.id)).status_code in {403, 404}
        control = {
            "title": "Change disposable fixture health state",
            "steps": [
                step(
                    "Change health",
                    "POST",
                    "/control",
                    "primary",
                    {"broken": True},
                    200,
                    [assertion("json_equals", "/changed", True)],
                )
            ],
        }
        assert execute(create(control))["status"] == "passed"
        failed = execute(create(health_plan), baseline_id=healthy["id"])
        assert failed["status"] == "failed" and failed["comparison"]["regressions"] == ["H1"], failed
        diagnosis = client.post(f"{root}/runs/{failed['id']}/interpret", headers=headers)
        assert diagnosis.status_code == 200, diagnosis.text
        assert all(set(item["evidence_ids"]) <= {"H1"} for item in diagnosis.json()["interpretation"]["findings"])
        load_plan = {"title": "Measure bounded sequential HTTP latency", "steps": [step(path="/slow")]}
        load = execute(create(load_plan), repeats=3, approve_load=True)
        assert load["status"] == "passed" and len(load["evidence"]) == 3
        summary = client.get(f"{root}/runs/{load['id']}/summary", headers=headers).json()
        assert (
            summary["samples"] == 3
            and summary["p95_ms"] >= 900
            and summary["runner_cleanup"].startswith("no persistent")
        )
        cancelled = create(load_plan)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(
                client.post,
                f"{root}/runs/{cancelled['id']}/execute",
                headers=headers,
                json={"approve_plan": True, "plan_hash": cancelled["plan_hash"], "repeats": 5, "approve_load": True},
            )
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                state = client.get(f"{root}/runs/{cancelled['id']}", headers=headers).json()
                if state["evidence"]:
                    break
                time.sleep(0.1)
            assert client.post(f"{root}/runs/{cancelled['id']}/cancel", headers=headers).status_code == 200
            assert pending.result(timeout=20).status_code == 202
        final = client.get(f"{root}/runs/{cancelled['id']}", headers=headers).json()
        assert final["status"] == "cancelled" and len(final["evidence"]) < 5, final
        with get_session_factory()() as state_db:
            assert state_db.get(BackendTestingRun, final["id"]).slot is None
        output = Path("outputs/phase12")
        output.mkdir(parents=True, exist_ok=True)
        (output / "runtime.json").write_text(
            json.dumps(
                {
                    "runs": receipts,
                    "ai_proposal": generated["proposal"],
                    "diagnosis": diagnosis.json()["interpretation"],
                    "load_summary": summary,
                    "cancelled": final,
                    "source_preview_survived": PreviewRuntime().running(preview_id),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    finally:
        stopped = client.post(f"{preview}/runs/{preview_id}/stop", headers=headers, json={"version_id": version})
        assert stopped.status_code in {200, 202}, stopped.text
        assert not PreviewRuntime().running(preview_id)
