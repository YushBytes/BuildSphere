"""HTTP API: end-to-end workflow, authentication, tenant isolation, error mapping."""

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

from .fixtures import IDEA, ScriptedLLM, output

API_KEY = os.environ["API_KEY"]
MARKER = "RAW_OUTPUT_7c1"


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def scripted(client):  # noqa: F811 — client fixture comes from tests.platform.conftest
    """Routes the API's IntelligenceService to a scripted LLM; returns a setter for per-test scripts."""
    state = {"llm": ScriptedLLM()}

    def _override(db=Depends(get_db)):
        return IntelligenceService(db, llm_factory=lambda: state["llm"])

    api_module.app.dependency_overrides[_service] = _override

    def set_scripts(**scripts):
        state["llm"] = ScriptedLLM(scripts)
        return state["llm"]

    yield set_scripts
    api_module.app.dependency_overrides.pop(_service, None)


@pytest.fixture()
def base(project):
    return f"/v1/projects/{project.id}/intelligence"


def _put_idea(client, base, user):
    return client.put(f"{base}/idea", json=IDEA, headers=auth(user.id))


# ── Workflow ────────────────────────────────────────────────────────────────


def test_full_workflow_over_http(client, scripted, base, user):
    r = _put_idea(client, base, user)
    assert r.status_code == 201 and r.json()["revision"] == 1
    assert _put_idea(client, base, user).status_code == 200  # identical resubmission: no new revision
    assert client.get(f"{base}/idea", headers=auth(user.id)).json()["content"]["title"] == "FitSlot"

    r = client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert r.status_code == 201
    body = r.json()
    assert body["kind"] == "requirements" and body["version"] == 1 and body["provider"] == "fake"
    assert body["content"]["requirements"][0]["id"] == "FR-001"

    qs = client.post(f"{base}/clarifications/generate", headers=auth(user.id))
    assert qs.status_code == 201 and qs.json()
    open_ids = [q["id"] for q in qs.json()]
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
    # The resolutions made requirements v1 stale; regenerate so they are incorporated.
    assert client.post(f"{base}/requirements/generate", headers=auth(user.id)).json()["version"] == 2

    for kind in ("srs", "feasibility", "technology", "architecture"):
        assert client.post(f"{base}/{kind}/generate", headers=auth(user.id)).status_code == 201, kind

    md = client.get(f"{base}/srs/versions/1/markdown", headers=auth(user.id))
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "## 21. Open questions" in md.text

    spec = client.get(f"{base}/specification", headers=auth(user.id)).json()
    assert spec["contract"] == "buildsphere.project-specification" and spec["schema_version"] == "1.1"
    assert spec["validation"]["ready_for_planning"] is True, spec["validation"]["errors"]

    snap = client.post(f"{base}/specification/snapshots", headers=auth(user.id))
    assert snap.status_code == 201 and snap.json()["content"]["specification_version"] == 1
    sha = snap.json()["content_sha256"]
    r = client.post(
        f"{base}/specification/snapshots/1/decision",
        headers=auth(user.id),
        json={"decision": "approved", "content_sha256": "0" * 64},
    )
    assert r.status_code == 409 and r.json()["code"] == "hash_mismatch"
    r = client.post(
        f"{base}/specification/snapshots/1/decision",
        headers=auth(user.id),
        json={"decision": "approved", "content_sha256": sha, "note": "ok"},
    )
    assert r.status_code == 201 and r.json()["decision"] == "approved" and r.json()["content_sha256"] == sha
    assert (
        client.get(f"{base}/specification/snapshots/1/decision", headers=auth(user.id)).json()["decision"] == "approved"
    )

    overview = client.get(base, headers=auth(user.id)).json()
    assert overview["idea_revision"] == 1 and overview["artifacts"]["architecture"]["version"] == 1
    assert overview["artifacts"]["specification"]["decision"] == "approved"


def test_artifact_versions_are_paginated(client, scripted, base, user):
    _put_idea(client, base, user)
    for _ in range(3):
        client.post(f"{base}/requirements/generate", headers=auth(user.id))
    page = client.get(f"{base}/artifacts/requirements/versions?limit=2&offset=1", headers=auth(user.id)).json()
    assert page["total"] == 3 and [i["version"] for i in page["items"]] == [2, 1]
    assert "content" not in page["items"][0]
    assert client.get(f"{base}/artifacts/requirements/versions/2", headers=auth(user.id)).json()["version"] == 2
    assert client.get(f"{base}/artifacts/requirements/versions/9", headers=auth(user.id)).status_code == 404
    assert client.get(f"{base}/artifacts/unknown-kind", headers=auth(user.id)).status_code == 422


def test_user_can_edit_requirements(client, scripted, base, user):
    _put_idea(client, base, user)
    client.post(f"{base}/requirements/generate", headers=auth(user.id))
    r = client.put(f"{base}/requirements", headers=auth(user.id), json=output("requirements"))
    assert r.status_code == 201 and r.json()["generated_by"] == "user" and r.json()["version"] == 2
    broken = output("requirements")
    broken["user_stories"][0]["requirement_ids"] = ["FR-999"]
    assert client.put(f"{base}/requirements", headers=auth(user.id), json=broken).status_code == 422


# ── Authentication and tenant isolation ─────────────────────────────────────


def test_api_key_is_required(client, scripted, base, user):
    assert client.get(f"{base}/idea", headers={"X-User-Id": user.id}).status_code == 401


def test_other_organizations_cannot_read_or_write(client, scripted, base, user, other_user, db):
    _put_idea(client, base, user)
    client.post(f"{base}/requirements/generate", headers=auth(user.id))
    # other_user owns a different organization with its own project
    org_b = organizations_repo.create(db, name="Org B", slug="org-b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()

    stranger = auth(other_user.id)
    for method, path in [
        ("get", "/idea"),
        ("get", "/artifacts/requirements"),
        ("get", "/specification"),
        ("get", "/clarifications"),
        ("get", ""),
        ("put", "/idea"),
        ("post", "/requirements/generate"),
        ("post", "/specification/snapshots"),
    ]:
        kwargs = {"json": IDEA} if method == "put" else {}
        r = getattr(client, method)(f"{base}{path}", headers=stranger, **kwargs)
        assert r.status_code == 403, (method, path, r.status_code)
        assert "FitSlot" not in r.text


def test_members_of_the_organization_can_use_intelligence(client, scripted, base, user, other_user, organization, db):
    organizations_repo.add_member(
        db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    assert _put_idea(client, base, other_user).status_code == 201
    assert client.post(f"{base}/requirements/generate", headers=auth(other_user.id)).status_code == 201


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
    _put_idea(client, base, user)
    r = client.post(f"{base}/srs/generate", headers=auth(user.id))
    assert r.status_code == 409 and r.json()["code"] == "precondition_failed"


def test_invalid_model_output_is_502_without_leaking_it(client, scripted, base, user):
    _put_idea(client, base, user)
    scripted(requirements=[f"garbage {MARKER}", f"garbage {MARKER}"])
    r = client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert r.status_code == 502 and r.json()["code"] == "invalid_ai_output"
    assert MARKER not in r.text
    assert client.get(f"{base}/artifacts/requirements", headers=auth(user.id)).status_code == 404


@pytest.mark.parametrize(
    "error,status_code,code",
    [
        (LLMTimeoutError("t"), 504, "ai_provider_timeout"),
        (LLMRateLimitError("r"), 503, "ai_provider_unavailable"),
        (LLMConfigurationError("GEMINI_API_KEY is not configured."), 503, "ai_provider_not_configured"),
    ],
)
def test_provider_errors_map_to_safe_statuses(client, scripted, base, user, error, status_code, code):
    _put_idea(client, base, user)
    scripted(requirements=[error])
    r = client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert (r.status_code, r.json()["code"]) == (status_code, code)
    assert "GEMINI_API_KEY" not in r.text


def test_exhausted_budget_returns_429_without_calling_the_provider(client, scripted, base, user, project, settings_env):
    settings_env(LLM_BUDGET_POLICY="enforce")
    _put_idea(client, base, user)
    llm = scripted()
    r = client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert (r.status_code, r.json()["code"], r.json()["budget_code"]) == (
        429,
        "budget_exceeded",
        "NO_BUDGET_CONFIGURED",
    )
    assert llm.tasks == []
    budget = {"scope_type": "organization", "period": "day", "limit_requests": 1}
    org_url = f"/platform/organizations/{project.organization_id}/budgets"
    assert client.put(org_url, json=budget, headers=auth(user.id)).status_code == 200
    assert client.post(f"{base}/requirements/generate", headers=auth(user.id)).status_code == 201
    r = client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert (r.status_code, r.json()["budget_code"]) == (429, "BUDGET_EXHAUSTED")
    assert llm.tasks == ["requirements"]


def test_answering_with_bad_question_ids(client, scripted, base, user):
    _put_idea(client, base, user)
    client.post(f"{base}/requirements/generate", headers=auth(user.id))
    assert (
        client.post(
            f"{base}/clarifications/answers",
            headers=auth(user.id),
            json={"answers": [{"question_id": "Q-404", "answer": "x"}]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{base}/clarifications/answers",
            headers=auth(user.id),
            json={"answers": [{"question_id": "drop table", "answer": "x"}]},
        ).status_code
        == 422
    )
    assert client.post(f"{base}/clarifications/answers", headers=auth(user.id), json={"answers": []}).status_code == 422


def test_only_admins_can_decide_specifications(client, scripted, base, user, other_user, organization, db):
    organizations_repo.add_member(
        db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    r = client.post(
        f"{base}/specification/snapshots/1/decision",
        headers=auth(other_user.id),
        json={"decision": "approved", "content_sha256": "0" * 64},
    )
    assert r.status_code == 403


def test_blocking_dismissal_without_assumption_is_422(client, scripted, base, user):
    _put_idea(client, base, user)
    client.post(f"{base}/requirements/generate", headers=auth(user.id))
    qs = client.post(f"{base}/clarifications/generate", headers=auth(user.id)).json()
    blocking = next(q for q in qs if q["blocks_architecture"])
    r = client.post(f"{base}/clarifications/{blocking['id']}/dismiss", headers=auth(user.id), json={"reason": "x"})
    assert r.status_code == 422 and r.json()["code"] == "invalid_resolution"
