"""HTTP API: asynchronous brief workflow, approval, planning, authentication, isolation, error mapping."""

import os

import pytest
from fastapi import Depends

import api as api_module
from src.intelligence.api import _service
from src.intelligence.service import IntelligenceService
from src.llm import LLMConfigurationError, LLMRateLimitError, LLMTimeoutError
from src.platform.api.deps import get_db
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.workflows.definitions import build_registry
from tests.workflow_support import run_until_settled

from .fixtures import IDEA, ScriptedLLM, output

API_KEY = os.environ["API_KEY"]
MARKER = "RAW_OUTPUT_7c1"


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def scripted(client):  # noqa: F811 — client fixture comes from tests.platform.conftest
    """
    Routes the API's IntelligenceService and the Boom workers' provider to a
    scripted LLM; returns a setter for per-test scripts.
    """
    state = {"llm": ScriptedLLM()}

    def _override(db=Depends(get_db)):
        return IntelligenceService(db, llm_factory=lambda: state["llm"])

    api_module.app.dependency_overrides[_service] = _override
    original = api_module.app.state.boom_registry
    api_module.app.state.boom_registry = build_registry(provider_factory=lambda: state["llm"])

    def set_scripts(**scripts):
        state["llm"] = ScriptedLLM(scripts)
        return state["llm"]

    yield set_scripts
    api_module.app.dependency_overrides.pop(_service, None)
    api_module.app.state.boom_registry = original


@pytest.fixture()
def base(project):
    return f"/v1/projects/{project.id}/intelligence"


def _put_idea(client, base, user):
    return client.put(f"{base}/idea", json=IDEA, headers=auth(user.id))


def _brief(client, base, user, **headers):
    """Starts a brief run and executes it on a test worker; returns the run as the API reports it."""
    r = client.post(f"{base}/brief-runs", headers={**auth(user.id), **headers})
    assert r.status_code in (200, 202), r.text
    run_until_settled(api_module.app.state.boom_registry, r.json()["id"])
    return client.get(f"{base}/brief-runs/{r.json()['id']}", headers=auth(user.id)).json()


def _task(run, key):
    return next(t for t in run["tasks"] if t["key"] == key)


def _resolve_all_open(client, base, user):
    for q in client.get(f"{base}/clarifications?status=open", headers=auth(user.id)).json():
        r = client.post(
            f"{base}/clarifications/answers",
            headers=auth(user.id),
            json={"answers": [{"question_id": q["id"], "answer": f"A clear answer for {q['id']}"}]},
        )
        assert r.status_code == 200


# ── Workflow ────────────────────────────────────────────────────────────────


def test_full_workflow_over_http(client, scripted, base, user, project):
    r = _put_idea(client, base, user)
    assert r.status_code == 201 and r.json()["revision"] == 1
    assert _put_idea(client, base, user).status_code == 200  # identical resubmission: no new revision

    # Run 1: generation happens in Boom tasks. Blocking questions are still open,
    # so the snapshot is not ready and nothing is offered for approval.
    run1 = _brief(client, base, user)
    assert run1["status"] == "completed" and run1["approval"] == "not_ready"
    assert run1["snapshot"]["ready_for_planning"] is False
    req = client.get(f"{base}/artifacts/requirements", headers=auth(user.id)).json()
    assert req["version"] == 1 and req["provider"] == "fake" and req["content"]["requirements"][0]["id"] == "FR-001"

    open_ids = [q["id"] for q in client.get(f"{base}/clarifications?status=open", headers=auth(user.id)).json()]
    assert open_ids
    first, rest = open_ids[0], open_ids[1:]
    r = client.post(
        f"{base}/clarifications/answers",
        headers=auth(user.id),
        json={"answers": [{"question_id": q, "answer": f"answer {q}"} for q in rest]},
    )
    assert r.status_code == 200 and all(q["status"] == "answered" for q in r.json())
    r = client.post(
        f"{base}/clarifications/{first}/dismiss",
        headers=auth(user.id),
        json={"reason": "later", "assumption": "Resolved by a documented default assumption"},
    )
    assert r.json()["status"] == "dismissed"
    assert client.get(f"{base}/clarifications?status=open", headers=auth(user.id)).json() == []

    # Run 2 regenerates what the resolutions made stale and stops at the approval gate.
    run2 = _brief(client, base, user)
    assert run2["status"] == "waiting_approval" and run2["approval"] == "waiting", run2
    assert client.get(f"{base}/artifacts/requirements", headers=auth(user.id)).json()["version"] == 2
    snap = run2["snapshot"]
    assert snap["ready_for_planning"] is True and snap["version"] == 2

    md = client.get(f"{base}/srs/versions/1/markdown", headers=auth(user.id))
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    spec = client.get(f"{base}/specification", headers=auth(user.id)).json()
    assert spec["contract"] == "buildsphere.project-specification" and spec["schema_version"] == "1.1"

    plans = f"/v1/projects/{project.id}/planning-runs"
    # Not approved yet: cannot be planned from.
    r = client.post(plans, json={"snapshot_version": 2}, headers=auth(user.id))
    assert (r.status_code, r.json()["code"]) == (409, "not_approved")

    approve = f"{base}/brief-runs/{run2['id']}/approval"
    r = client.post(approve, headers=auth(user.id), json={"decision": "approved", "content_sha256": "0" * 64})
    assert r.status_code == 409 and r.json()["code"] == "hash_mismatch"
    r = client.post(
        approve, headers=auth(user.id), json={"decision": "approved", "content_sha256": snap["content_sha256"]}
    )
    assert r.status_code == 200 and r.json()["status"] == "completed" and r.json()["approval"] == "approved"
    decision = client.get(f"{base}/specification/snapshots/2/decision", headers=auth(user.id)).json()
    assert decision["decision"] == "approved"
    again = client.post(
        approve, headers=auth(user.id), json={"decision": "approved", "content_sha256": snap["content_sha256"]}
    )
    assert again.status_code == 409 and again.json()["code"] == "not_waiting_for_approval"
    assert client.get(base, headers=auth(user.id)).json()["artifacts"]["specification"]["decision"] == "approved"

    # Planning from the approved snapshot: validated at creation and again inside the task.
    keyed = {**auth(user.id), "Idempotency-Key": "plan-1"}
    r = client.post(plans, json={"snapshot_version": 2}, headers=keyed)
    assert r.status_code == 202 and r.json()["spec_snapshot_sha256"] == snap["content_sha256"]
    assert client.post(plans, json={"snapshot_version": 2}, headers=keyed).status_code == 200
    assert client.post(plans, json={"snapshot_version": 1}, headers=keyed).status_code == 409
    assert run_until_settled(api_module.app.state.boom_registry, r.json()["id"]) == "completed"
    page = client.get(f"/v1/projects/{project.id}/artifacts?run_id={r.json()['id']}", headers=auth(user.id)).json()
    [artifact] = page["items"]
    assert artifact["artifact_type"] == "engineering_plan"
    content = client.get(f"/v1/projects/{project.id}/artifacts/{artifact['id']}/content", headers=auth(user.id))
    plan_doc = content.json()
    assert plan_doc["specification"] == {
        "version": 2,
        "sha256": snap["content_sha256"],
        "canonicalization": "bs-json-c14n/1",
    }
    assert plan_doc["workstreams"] and plan_doc["summary"]["requirements"] >= 1
    # Deterministic: a second planning run produces byte-identical content.
    r2 = client.post(plans, json={"snapshot_version": 2}, headers=auth(user.id))
    run_until_settled(api_module.app.state.boom_registry, r2.json()["id"])
    page2 = client.get(f"/v1/projects/{project.id}/artifacts?run_id={r2.json()['id']}", headers=auth(user.id)).json()
    assert page2["items"][0]["sha256"] == artifact["sha256"]


def test_a_rejected_snapshot_fails_the_run(client, scripted, base, user):
    _put_idea(client, base, user)
    _brief(client, base, user)
    _resolve_all_open(client, base, user)
    run = _brief(client, base, user)
    assert run["approval"] == "waiting", run
    r = client.post(
        f"{base}/brief-runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "rejected", "content_sha256": run["snapshot"]["content_sha256"]},
    )
    assert r.json()["status"] == "failed" and r.json()["approval"] == "rejected"


def test_brief_runs_are_idempotent_and_reuse_fresh_artifacts(client, scripted, base, user):
    _put_idea(client, base, user)
    llm = scripted()
    first = _brief(client, base, user, **{"Idempotency-Key": "k"})
    again = client.post(f"{base}/brief-runs", headers={**auth(user.id), "Idempotency-Key": "k"})
    assert again.status_code == 200 and again.json()["id"] == first["id"]
    calls = len(llm.tasks)
    second = _brief(client, base, user)  # nothing changed: every generation step is skipped as fresh
    assert len(llm.tasks) == calls
    assert _task(second, "requirements")["status"] == "skipped"


def test_synchronous_generation_is_retired(client, scripted, base, user):
    _put_idea(client, base, user)
    for path in ("/requirements/generate", "/srs/generate", "/clarifications/generate"):
        r = client.post(f"{base}{path}", headers=auth(user.id))
        assert r.status_code == 410 and r.json()["replacement"].endswith("/intelligence/brief-runs"), path


def test_artifact_versions_are_paginated(client, scripted, base, user):
    _put_idea(client, base, user)
    _brief(client, base, user)
    for _ in range(2):
        client.put(f"{base}/requirements", headers=auth(user.id), json=output("requirements"))
    page = client.get(f"{base}/artifacts/requirements/versions?limit=2&offset=1", headers=auth(user.id)).json()
    assert page["total"] == 3 and [i["version"] for i in page["items"]] == [2, 1]
    assert "content" not in page["items"][0]
    assert client.get(f"{base}/artifacts/requirements/versions/2", headers=auth(user.id)).json()["version"] == 2
    assert client.get(f"{base}/artifacts/requirements/versions/9", headers=auth(user.id)).status_code == 404
    assert client.get(f"{base}/artifacts/unknown-kind", headers=auth(user.id)).status_code == 422


def test_user_can_edit_requirements(client, scripted, base, user):
    _put_idea(client, base, user)
    _brief(client, base, user)
    r = client.put(f"{base}/requirements", headers=auth(user.id), json=output("requirements"))
    assert r.status_code == 201 and r.json()["generated_by"] == "user" and r.json()["version"] == 2
    broken = output("requirements")
    broken["user_stories"][0]["requirement_ids"] = ["FR-999"]
    assert client.put(f"{base}/requirements", headers=auth(user.id), json=broken).status_code == 422


# ── Authentication and tenant isolation ─────────────────────────────────────


def test_api_key_is_required(client, scripted, base, user):
    assert client.get(f"{base}/idea", headers={"X-User-Id": user.id}).status_code == 401
    assert client.post(f"{base}/brief-runs", headers={"X-User-Id": user.id}).status_code == 401


def test_other_organizations_cannot_read_or_write(client, scripted, base, user, other_user, db):
    _put_idea(client, base, user)
    run = _brief(client, base, user)
    # other_user owns a different organization with its own project
    org_b = organizations_repo.create(db, name="Org B", slug="org-b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()

    stranger = auth(other_user.id)
    for method, path in [
        ("get", "/idea"),
        ("get", "/artifacts/requirements"),
        ("get", "/specification"),
        ("get", "/clarifications"),
        ("get", ""),
        ("put", "/idea"),
        ("post", "/brief-runs"),
        ("get", f"/brief-runs/{run['id']}"),
        ("post", f"/brief-runs/{run['id']}/approval"),
        ("post", "/specification/snapshots"),
    ]:
        kwargs = {"json": IDEA} if method == "put" else {}
        if path.endswith("/approval"):
            kwargs = {"json": {"decision": "approved", "content_sha256": "0" * 64}}
        r = getattr(client, method)(f"{base}{path}", headers=stranger, **kwargs)
        assert r.status_code == 403, (method, path, r.status_code)
        assert "FitSlot" not in r.text
    # Their own project id with our run id: not found.
    r = client.get(f"/v1/projects/{project_b.id}/intelligence/brief-runs/{run['id']}", headers=stranger)
    assert r.status_code == 404


def test_members_can_run_briefs_but_only_admins_approve(client, scripted, base, user, other_user, organization, db):
    organizations_repo.add_member(
        db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    assert _put_idea(client, base, other_user).status_code == 201
    _brief(client, base, other_user)
    _resolve_all_open(client, base, other_user)
    run = _brief(client, base, other_user)
    assert run["approval"] == "waiting"
    body = {"decision": "approved", "content_sha256": run["snapshot"]["content_sha256"]}
    assert (
        client.post(f"{base}/brief-runs/{run['id']}/approval", headers=auth(other_user.id), json=body).status_code
        == 403
    )
    r = client.post(
        f"{base}/specification/snapshots/1/decision",
        headers=auth(other_user.id),
        json={"decision": "approved", "content_sha256": "0" * 64},
    )
    assert r.status_code == 403
    assert client.post(f"{base}/brief-runs/{run['id']}/approval", headers=auth(user.id), json=body).status_code == 200


def test_unknown_project_is_404(client, scripted, user):
    assert client.get("/v1/projects/does-not-exist/intelligence/idea", headers=auth(user.id)).status_code == 404


# ── Validation and error mapping ────────────────────────────────────────────


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "x"},
        {"title": "x", "description": ""},
        {"title": "x", "description": "d" * 10001},
        {"title": "x", "description": "d", "desired_features": ["f"] * 51},
    ],
)
def test_invalid_idea_input_is_422(client, scripted, base, user, payload):
    assert client.put(f"{base}/idea", json=payload, headers=auth(user.id)).status_code == 422


def test_missing_prerequisite_is_409(client, scripted, base, user):
    r = client.post(f"{base}/brief-runs", headers=auth(user.id))
    assert r.status_code == 409 and r.json()["code"] == "precondition_failed"


def test_invalid_model_output_fails_the_task_without_leaking_it(client, scripted, base, user):
    _put_idea(client, base, user)
    scripted(requirements=[f"garbage {MARKER}"])
    run = _brief(client, base, user)
    task = _task(run, "requirements")
    assert run["status"] == "failed" and task["error_code"] == "INVALID_AI_OUTPUT" and task["attempt_count"] == 3
    assert MARKER not in str(run)
    events = client.get(f"/v1/projects/{run['project_id']}/runs/{run['id']}/events", headers=auth(user.id)).text
    assert MARKER not in events
    assert client.get(f"{base}/artifacts/requirements", headers=auth(user.id)).status_code == 404


@pytest.mark.parametrize(
    "error,code,attempts",
    [
        (LLMTimeoutError("t"), "PROVIDER_TIMEOUT", 3),
        (LLMRateLimitError("r"), "PROVIDER_RATELIMIT", 3),
        (LLMConfigurationError("GEMINI_API_KEY is not configured."), "PROVIDER_CONFIGURATION", 1),
    ],
)
def test_provider_errors_become_safe_task_failures(client, scripted, base, user, error, code, attempts):
    _put_idea(client, base, user)
    scripted(requirements=[error])
    run = _brief(client, base, user)
    task = _task(run, "requirements")
    assert (run["status"], task["error_code"], task["attempt_count"]) == ("failed", code, attempts)
    assert {t["status"] for t in run["tasks"] if t["key"] != "requirements"} == {"cancelled"}
    assert "GEMINI_API_KEY" not in str(run)


def test_budget_denial_fails_the_task_without_calling_the_provider(
    client, scripted, base, user, project, settings_env, db
):
    from src.platform.usage.models import UsageLedgerEntry

    settings_env(LLM_BUDGET_POLICY="enforce")
    _put_idea(client, base, user)
    llm = scripted()
    run = _brief(client, base, user)
    assert _task(run, "requirements")["error_code"] == "NO_BUDGET_CONFIGURED" and llm.tasks == []
    budget = {"scope_type": "organization", "period": "day", "limit_requests": 1}
    r = client.put(f"/platform/organizations/{project.organization_id}/budgets", json=budget, headers=auth(user.id))
    assert r.status_code == 200
    assert client.post(f"/v1/projects/{project.id}/runs/{run['id']}/resume", headers=auth(user.id)).status_code == 200
    run_until_settled(api_module.app.state.boom_registry, run["id"])
    run = client.get(f"{base}/brief-runs/{run['id']}", headers=auth(user.id)).json()
    assert _task(run, "requirements")["status"] == "succeeded"
    assert _task(run, "clarifications")["error_code"] == "BUDGET_EXHAUSTED"
    assert llm.tasks == ["requirements"]
    db.expire_all()
    [entry] = db.query(UsageLedgerEntry).all()
    assert (entry.run_id, entry.status, entry.outcome) == (run["id"], "settled", "succeeded")
    assert entry.task_id == _task(run, "requirements")["id"]


def test_answering_with_bad_question_ids(client, scripted, base, user):
    _put_idea(client, base, user)
    _brief(client, base, user)
    bad = {"answers": [{"question_id": "Q-404", "answer": "x"}]}
    assert client.post(f"{base}/clarifications/answers", headers=auth(user.id), json=bad).status_code == 404
    bad = {"answers": [{"question_id": "drop table", "answer": "x"}]}
    assert client.post(f"{base}/clarifications/answers", headers=auth(user.id), json=bad).status_code == 422
    assert client.post(f"{base}/clarifications/answers", headers=auth(user.id), json={"answers": []}).status_code == 422


def test_blocking_dismissal_without_assumption_is_422(client, scripted, base, user):
    _put_idea(client, base, user)
    _brief(client, base, user)
    qs = client.get(f"{base}/clarifications?status=open", headers=auth(user.id)).json()
    blocking = next(q for q in qs if q["blocks_architecture"])
    r = client.post(f"{base}/clarifications/{blocking['id']}/dismiss", headers=auth(user.id), json={"reason": "x"})
    assert r.status_code == 422 and r.json()["code"] == "invalid_resolution"
