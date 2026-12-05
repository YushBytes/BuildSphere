"""
API -> Boom -> Agent Runtime -> fake provider -> artifacts/results, for the three
built-in agents, plus authorization, tenant isolation, approvals over HTTP and
secret hygiene.
"""

import json
import os

import pytest
from sqlalchemy import select

import api as api_module
from src.agents.models import AgentAction, AgentExecution
from src.boom.engine import service as engine
from src.boom.engine.models import WorkflowEvent
from src.intelligence.contracts.v1 import IdeaInput
from src.intelligence.service import IntelligenceService
from src.platform.artifacts.models import Artifact
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import BRIEF, PLAN, build_registry
from tests.intelligence.fixtures import IDEA
from tests.workflow_support import run_until_settled

from .conftest import ScriptedAgentLLM, call, final

API_KEY = os.environ["API_KEY"]


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def wired(client):  # noqa: F811
    llm = ScriptedAgentLLM()
    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    agents = build_agent_registry()
    api_module.app.state.agent_registry = agents
    api_module.app.state.boom_registry = build_registry(provider_factory=lambda: llm, agent_registry=agents)
    yield llm
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def _registry():
    return api_module.app.state.boom_registry


@pytest.fixture()
def approved(wired, db, project, user):
    """An approved snapshot with its deterministic plan, produced by the real Phase 3 workflows."""
    svc = IntelligenceService(db, llm_factory=lambda: wired.intelligence)
    svc.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    for round_ in (1, 2):
        run, _ = engine.create_run(
            db,
            _registry(),
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=BRIEF,
            actor_id=user.id,
        )
        status = run_until_settled(_registry(), run.id)
        if round_ == 1:
            for q in svc.list_clarifications(project, status="open"):
                svc.answer_clarifications(project, [(q.key, f"A clear answer for {q.key}")], user)
    assert status == "waiting_approval"
    row = svc.latest_artifact(project, "specification")
    svc.decide_specification(
        project, row.version, decision="approved", content_sha256=row.content_sha256, note=None, actor=user
    )
    engine.resolve_gate(db, _registry(), run.id, "approval", approved=True, actor="user:test")
    plan_run, _ = engine.create_run(
        db,
        _registry(),
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=PLAN,
        run_input={"snapshot_version": row.version},
        actor_id=user.id,
        snapshot=(row.id, row.version, row.content_sha256),
    )
    assert run_until_settled(_registry(), plan_run.id) == "completed"
    db.expire_all()
    plan = db.execute(select(Artifact).where(Artifact.run_id == plan_run.id)).scalar_one()
    plan_sha = json.loads(open(_blob(plan), "rb").read())["plan_sha256"]
    return {"version": row.version, "sha256": row.content_sha256, "plan_sha256": plan_sha}


def _blob(artifact):
    from pathlib import Path

    from src.config import get_settings
    from src.platform.workspace import project_root

    return (
        project_root(Path(get_settings().workspace_root), artifact.organization_id, artifact.project_id)
        / artifact.storage_ref
    )


def _submit(client, project, user, body, **headers):
    return client.post(f"/v1/projects/{project.id}/agent-executions", json=body, headers={**auth(user.id), **headers})


def _execute(client, project, user, body):
    r = _submit(client, project, user, body)
    assert r.status_code in (200, 202), r.text
    run_until_settled(_registry(), r.json()["run_id"])
    return client.get(
        f"/v1/projects/{project.id}/agent-executions/{r.json()['execution_id']}", headers=auth(user.id)
    ).json()


# ── Definitions ─────────────────────────────────────────────────────────────


def test_agents_are_discoverable(client, wired, user):
    items = client.get("/v1/agents", headers=auth(user.id)).json()["items"]
    assert {i["agent_id"] for i in items} == {
        "requirements_analyst",
        "architecture_analyst",
        "engineering_planner",
        "repository_analyst",
        "quality_analyst",
        "root_cause_analyst",
        "repair_planner",
        "release_analyst",
    }
    detail = client.get("/v1/agents/engineering_planner?version=1", headers=auth(user.id)).json()
    assert detail["input_schema"]["type"] == "object" and "deterministic_plan_sha256" in json.dumps(
        detail["output_schema"]
    )
    proposal = next(t for t in detail["tool_details"] if t["tool"] == "plan.propose_changes@1")
    assert proposal["requires_approval"] and proposal["mutating"] and not proposal["external_side_effects"]
    assert client.get("/v1/agents/engineering_planner?version=9", headers=auth(user.id)).status_code == 404
    assert client.get("/v1/agents", headers={"X-API-Key": API_KEY}).status_code == 401


# ── Built-in agents end to end ──────────────────────────────────────────────


def test_requirements_analyst_on_an_approved_snapshot(client, wired, approved, project, user, db):
    wired.scripts["requirements_analyst"] = [
        call("specification.get_section", section="requirements"),
        final(
            summary="Seven requirements; payments need detail.",
            functional=[{"statement": "Members book classes.", "references": ["FR-001"]}],
            non_functional=[{"statement": "Performance target stated.", "references": ["NFR-001"]}],
            ambiguities=[
                {
                    "description": "Payment provider unspecified.",
                    "question": "Which provider?",
                    "references": ["FR-002"],
                }
            ],
            missing_information=[{"topic": "Refunds", "why_needed": "Billing rules depend on it."}],
        ),
    ]
    result = _execute(
        client, project, user, {"agent_id": "requirements_analyst", "snapshot_version": approved["version"]}
    )
    assert result["status"] == "succeeded" and result["output"]["modifies_approved_brief"] is False
    assert result["usage"]["requests"] == 2 and result["completion_reason"] == "final_answer"
    assert [a["tool"] for a in result["actions"]] == ["specification.get_section@1", None]
    artifact = db.get(Artifact, result["artifact_ids"][0])
    assert artifact.artifact_type == "agent_result"
    assert (
        client.get(f"/v1/projects/{project.id}/artifacts/{artifact.id}/content", headers=auth(user.id)).json()["output"]
        == result["output"]
    )


def test_requirements_analyst_rejects_made_up_references_and_works_from_text(client, wired, project, user):
    wired.scripts["requirements_analyst"] = [
        final(summary="s", functional=[{"statement": "x", "references": ["FR-999"]}]),
        final(summary="From the supplied text.", missing_information=[{"topic": "Scale", "why_needed": "Sizing."}]),
    ]
    result = _execute(
        client,
        project,
        user,
        {"agent_id": "requirements_analyst", "input": {"requirements_text": "Members book classes."}},
    )
    assert result["status"] == "succeeded"
    assert [a["status"] for a in result["actions"]] == ["invalid", "accepted"]
    assert "FR-999" in wired.prompts[1]  # the evidence check told the model what was wrong


def test_architecture_analyst(client, wired, approved, project, user):
    wired.scripts["architecture_analyst"] = [
        call("specification.get_section", section="architecture"),
        final(
            summary="Coherent modular design.",
            risks=[
                {
                    "category": "reliability",
                    "severity": "medium",
                    "description": "Single database.",
                    "references": ["CMP-01"],
                }
            ],
            recommendations=[{"title": "Add a read replica", "rationale": "Availability.", "references": ["CMP-01"]}],
        ),
    ]
    result = _execute(
        client, project, user, {"agent_id": "architecture_analyst", "snapshot_version": approved["version"]}
    )
    assert result["status"] == "succeeded"
    assert result["output"]["verified_implementation"] is False
    assert result["output"]["recommendations"][0]["status"] == "proposed"


def test_engineering_planner_proposal_requires_approval_and_never_changes_the_plan(
    client, wired, approved, project, user, other_user, organization, db
):
    proposal = {
        "title": "Split booking",
        "changes": [
            {
                "workstream_id": "WS-001",
                "kind": "split",
                "description": "Split booking and payments.",
                "requirement_refs": ["FR-001"],
            }
        ],
    }

    def final_with_artifact(prompt):
        artifact_id = next(
            a.observation["artifact_id"]
            for a in db.query(AgentAction).all()
            if a.tool_ref == "plan.propose_changes@1" and a.status == "executed"
        )
        return final(
            summary="One split proposed.",
            deterministic_plan_sha256=approved["plan_sha256"],
            suggestions=[
                {"workstream_id": "WS-001", "kind": "split", "description": "Split it.", "requirement_refs": ["FR-001"]}
            ],
            proposal_artifact_id=artifact_id,
        )

    wired.scripts["engineering_planner"] = [
        call("plan.get_engineering_plan"),
        call("plan.propose_changes", **proposal),
        final_with_artifact,
    ]
    plans_before = db.query(Artifact).filter_by(artifact_type="engineering_plan").count()
    r = _submit(client, project, user, {"agent_id": "engineering_planner", "snapshot_version": approved["version"]})
    run_id, execution_id = r.json()["run_id"], r.json()["execution_id"]
    assert run_until_settled(_registry(), run_id) == "waiting_approval"
    base = f"/v1/projects/{project.id}"
    state = client.get(f"{base}/agent-executions/{execution_id}", headers=auth(user.id)).json()
    assert state["status"] == "awaiting_approval"
    [pending] = client.get(f"{base}/agent-executions/{execution_id}/approvals", headers=auth(user.id)).json()["items"]
    assert pending["status"] == "pending" and pending["input"]["title"] == "Split booking"
    # Phase 11: the project-level list (Approval Center) shows it; read-only, decisions stay on the decision route.
    listed = client.get(f"{base}/agent-approvals?status=pending", headers=auth(user.id)).json()["items"]
    assert [(a["id"], a["execution_id"], a["agent_id"]) for a in listed] == [
        (pending["id"], execution_id, "engineering_planner")
    ]
    decide = f"{base}/agent-approvals/{pending['id']}/decision"
    organizations_repo.add_member(
        db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    body = {"decision": "approved", "operation_sha256": pending["operation_sha256"]}
    assert client.post(decide, json=body, headers=auth(other_user.id)).status_code == 403  # members cannot approve
    r = client.post(decide, json={**body, "operation_sha256": "0" * 64}, headers=auth(user.id))
    assert (r.status_code, r.json()["code"]) == (409, "operation_mismatch")
    r = client.post(decide, json={**body, "note": "fine"}, headers=auth(user.id))
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided_by"] == user.id
    assert client.post(decide, json=body, headers=auth(user.id)).json()["code"] == "approval_not_pending"
    assert client.get(f"{base}/agent-approvals?status=pending", headers=auth(user.id)).json()["items"] == []
    approved_list = client.get(f"{base}/agent-approvals?status=approved", headers=auth(user.id)).json()["items"]
    assert approved_list[0]["id"] == pending["id"]
    assert run_until_settled(_registry(), run_id) == "completed"
    result = client.get(f"{base}/agent-executions/{execution_id}", headers=auth(user.id)).json()
    assert result["status"] == "succeeded" and result["output"]["applied"] is False
    db.expire_all()
    proposal_row = db.get(Artifact, result["output"]["proposal_artifact_id"])
    assert proposal_row.artifact_type == "plan_change_proposal" and proposal_row.metadata_json["applied"] is False
    assert proposal_row.id in result["artifact_ids"]
    assert db.query(Artifact).filter_by(artifact_type="engineering_plan").count() == plans_before  # plan untouched
    events = [e.event_type for e in db.query(WorkflowEvent).filter_by(run_id=run_id).order_by(WorkflowEvent.seq)]
    for name in (
        "AGENT_APPROVAL_REQUESTED",
        "TASK_SUSPENDED",
        "AGENT_APPROVAL_DECIDED",
        "TASK_RESUMED",
        "AGENT_TOOL_EXECUTED",
        "AGENT_COMPLETED",
    ):
        assert name in events


def test_all_builtin_agents_share_one_runtime(wired):
    registry = api_module.app.state.boom_registry
    handler = registry.get_handler("agent.execute", 1)
    assert {a.agent_id for a in handler.agents.list()} == {
        "requirements_analyst",
        "architecture_analyst",
        "engineering_planner",
        "repository_analyst",
        "quality_analyst",
        "root_cause_analyst",
        "repair_planner",
        "release_analyst",
    }
    assert registry.get_workflow("agent_execution").tasks[0].task_type == "agent.execute"


# ── Submission validation ───────────────────────────────────────────────────


def test_submission_validation(client, wired, project, user, db):
    def code(body):
        r = _submit(client, project, user, body)
        return r.status_code, r.json().get("code")

    assert code({"agent_id": "nobody"}) == (404, "unknown_agent")
    assert code({"agent_id": "requirements_analyst", "input": {"surprise": 1}}) == (422, "invalid_agent_input")
    assert code({"agent_id": "requirements_analyst", "input": {}}) == (422, "invalid_agent_input")  # needs text
    assert code({"agent_id": "architecture_analyst"}) == (422, "snapshot_required")
    assert code({"agent_id": "architecture_analyst", "snapshot_version": 1}) == (409, "snapshot_not_found")
    assert code(
        {"agent_id": "requirements_analyst", "input": {"requirements_text": "x"}, "artifact_ids": ["missing"]}
    ) == (404, "artifact_not_found")
    assert _submit(client, project, user, {"agent_id": "requirements_analyst"} | {"x": 1}).status_code == 422


def test_unapproved_snapshots_cannot_be_used(client, wired, project, user, db):
    svc = IntelligenceService(db, llm_factory=lambda: wired.intelligence)
    svc.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    for round_ in (1, 2):
        run, _ = engine.create_run(
            db,
            _registry(),
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=BRIEF,
            actor_id=user.id,
        )
        status = run_until_settled(_registry(), run.id)
        version = svc.latest_artifact(project, "specification").version
        if round_ == 1:  # not ready yet
            r = _submit(client, project, user, {"agent_id": "architecture_analyst", "snapshot_version": version})
            assert (r.status_code, r.json()["code"]) == (409, "not_ready")
            for q in svc.list_clarifications(project, status="open"):
                svc.answer_clarifications(project, [(q.key, f"A clear answer for {q.key}")], user)
    assert status == "waiting_approval"  # ready, but nobody approved it
    r = _submit(client, project, user, {"agent_id": "architecture_analyst", "snapshot_version": version})
    assert (r.status_code, r.json()["code"]) == (409, "not_approved")


def test_idempotent_submission(client, wired, project, user):
    body = {"agent_id": "requirements_analyst", "input": {"requirements_text": "Members book classes."}}
    first = _submit(client, project, user, body, **{"Idempotency-Key": "k1"})
    again = _submit(client, project, user, body, **{"Idempotency-Key": "k1"})
    assert (first.status_code, again.status_code) == (202, 200)
    assert first.json()["execution_id"] == again.json()["execution_id"]
    changed = _submit(
        client, project, user, {**body, "input": {"requirements_text": "Other."}}, **{"Idempotency-Key": "k1"}
    )
    assert (changed.status_code, changed.json()["code"]) == (409, "idempotency_conflict")


# ── Tenant isolation and secrets ────────────────────────────────────────────


def test_cross_tenant_access_is_denied(client, wired, project, user, other_user, db):
    wired.scripts["requirements_analyst"] = [final(summary="ok")]
    result = _execute(
        client,
        project,
        user,
        {"agent_id": "requirements_analyst", "input": {"requirements_text": "Members book classes."}},
    )
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    stranger, base = auth(other_user.id), f"/v1/projects/{project.id}"
    eid = result["execution_id"]
    for method, path, body in [
        ("post", "/agent-executions", {"agent_id": "requirements_analyst", "input": {"requirements_text": "x"}}),
        ("get", "/agent-executions", None),
        ("get", f"/agent-executions/{eid}", None),
        ("get", f"/agent-executions/{eid}/actions", None),
        ("get", f"/agent-executions/{eid}/approvals", None),
        ("post", "/agent-approvals/any/decision", {"decision": "approved", "operation_sha256": "0" * 64}),
    ]:
        r = getattr(client, method)(f"{base}{path}", headers=stranger, **({"json": body} if body else {}))
        assert r.status_code == 403, (method, path)
    # Their own project with our ids: not found. Our artifact cannot be granted to their execution.
    assert client.get(f"/v1/projects/{project_b.id}/agent-executions/{eid}", headers=stranger).status_code == 404
    r = client.post(
        f"/v1/projects/{project_b.id}/agent-executions",
        headers=stranger,
        json={
            "agent_id": "requirements_analyst",
            "input": {"requirements_text": "x"},
            "artifact_ids": result["artifact_ids"],
        },
    )
    assert (r.status_code, r.json()["code"]) == (404, "artifact_not_found")


def test_secrets_never_reach_prompts_actions_events_or_results(client, wired, project, user, db):
    secret = os.environ["API_KEY"]
    wired.scripts["requirements_analyst"] = [call("project.get_metadata"), final(summary=f"done {secret}")]
    result = _execute(
        client,
        project,
        user,
        {"agent_id": "requirements_analyst", "input": {"requirements_text": "Members book classes."}},
    )
    for prompt in wired.prompts + wired.system:
        assert secret not in prompt and os.environ["GEMINI_API_KEY"] not in prompt
    db.expire_all()
    execution = db.get(AgentExecution, result["execution_id"])
    stored = json.dumps([a.observation for a in db.query(AgentAction).filter_by(execution_id=execution.id)])
    events = json.dumps([e.payload for e in db.query(WorkflowEvent).filter_by(run_id=execution.run_id)])
    assert secret not in stored and secret not in events
    assert "reasoning" not in json.dumps(result).lower()


def test_approvals_cannot_be_decided_after_cancellation_or_expiry(client, wired, approved, project, user, db):
    from datetime import UTC, datetime, timedelta

    from src.agents.models import AgentApproval

    proposal = {"title": "t", "changes": [{"kind": "risk_note", "description": "d"}]}
    base = f"/v1/projects/{project.id}"
    for scenario in ("cancelled", "expired"):
        wired.scripts["engineering_planner"] = [call("plan.propose_changes", **proposal)]
        r = _submit(client, project, user, {"agent_id": "engineering_planner", "snapshot_version": approved["version"]})
        run_id, execution_id = r.json()["run_id"], r.json()["execution_id"]
        assert run_until_settled(_registry(), run_id) == "waiting_approval"
        [pending] = client.get(f"{base}/agent-executions/{execution_id}/approvals", headers=auth(user.id)).json()[
            "items"
        ]
        if scenario == "cancelled":
            assert client.post(f"{base}/runs/{run_id}/cancel", headers=auth(user.id)).status_code == 200
            expected = "execution_not_waiting"
        else:
            db.execute(
                AgentApproval.__table__.update()
                .where(AgentApproval.id == pending["id"])
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            db.commit()
            expected = "approval_expired"
        r = client.post(
            f"{base}/agent-approvals/{pending['id']}/decision",
            headers=auth(user.id),
            json={"decision": "approved", "operation_sha256": pending["operation_sha256"]},
        )
        assert (r.status_code, r.json()["code"]) == (409, expected), scenario
        if scenario == "expired":
            run_until_settled(_registry(), run_id)
            actions = client.get(f"{base}/agent-executions/{execution_id}/actions", headers=auth(user.id)).json()
            assert actions["items"][0]["error_code"] == "APPROVAL_EXPIRED"  # never executed
