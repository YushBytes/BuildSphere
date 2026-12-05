"""The Release Analyst: read-only, metered, evidence-cited, and unable to approve anything (fake LLM only)."""

from src.agents.models import AgentAction
from src.platform.usage.models import UsageLedgerEntry
from tests.agents.conftest import call, final
from tests.workflow_support import run_until_settled

from .conftest import auth, base, get_case, open_case, registry, setup_delivery


def test_release_analyst_is_read_only_metered_and_cannot_approve(client, db, project, user, delivery, wired):
    ctx = setup_delivery(client, db, project, user)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    assert case["state"] == "AWAITING_APPROVAL"
    wired["llm"].scripts["release_analyst"] = [
        call("delivery.get_case"),
        call("delivery.read_diff", path="app/core.py"),
        final(summary="Adds sub() and a constant.", recommendation="ready_for_human_review", approves=True),
        final(
            summary="Adds sub() and app/extra.py.",
            recommendation="ready_for_human_review",
            risks=[{"statement": "new module", "severity": "low", "evidence": ["app/extra.py"]}],
        ),
    ]
    result = _run(client, project, user, case["id"])
    assert result["status"] == "succeeded", result
    # approves=True is refused by the output schema: the analyst can never approve.
    assert [a["status"] for a in result["actions"]] == ["executed", "executed", "invalid", "accepted"]
    assert result["output"]["approves"] is False and result["output"]["kind"] == "advisory"
    assert db.query(UsageLedgerEntry).filter_by(run_id=result["run_id"]).count() == 4  # every step metered
    observed = str([a.observation for a in db.query(AgentAction).all()])
    assert "credential_ref" not in observed
    # The analyst changed nothing: the case still waits for a person.
    assert get_case(client, project, user, case["id"])["state"] == "AWAITING_APPROVAL"


def test_release_analyst_must_cite_recorded_evidence(client, db, project, user, delivery, wired):
    ctx = setup_delivery(client, db, project, user)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    wired["llm"].scripts["release_analyst"] = [
        call("delivery.get_case"),
        final(
            summary="Adds sub().",
            recommendation="ready_for_human_review",
            risks=[{"statement": "new public function", "severity": "low", "evidence": ["made/up.py"]}],
        ),
        final(
            summary="Adds app/extra.py.",
            recommendation="needs_attention",
            risks=[{"statement": "new module", "severity": "medium", "evidence": ["app/extra.py"]}],
        ),
    ]
    result = _run(client, project, user, case["id"])
    assert [a["status"] for a in result["actions"]] == ["executed", "invalid", "accepted"]
    assert result["output"]["risks"][0]["evidence"] == ["app/extra.py"]


def _run(client, project, user, case_id):  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(
        f"/v1/projects/{project.id}/agent-executions",
        headers=auth(user.id),
        json={"agent_id": "release_analyst", "input": {"case_id": case_id}},
    )
    assert r.status_code == 202, r.text
    run_until_settled(registry(), r.json()["run_id"])
    return client.get(
        f"/v1/projects/{project.id}/agent-executions/{r.json()['execution_id']}", headers=auth(user.id)
    ).json()


def test_delivery_tools_are_read_only():
    from src.workflows.agents import build_agent_registry

    tools = [t for t in build_agent_registry().tools.all() if t.tool_id.startswith("delivery.")]
    assert {t.ref for t in tools} == {"delivery.get_case@1", "delivery.read_diff@1"}
    for t in tools:
        assert not t.mutating and not t.requires_approval and not t.external_side_effects
        assert {p.value for p in t.permissions} == {"delivery.read"}


def test_release_analyst_cannot_read_another_projects_case(client, db, project, user, other_user, delivery, wired):
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations as orgs
    from src.platform.repositories import projects as projects_repo

    ctx = setup_delivery(client, db, project, user)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    org_b = orgs.create(db, name="B", slug="b-delivery")
    orgs.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    wired["llm"].scripts["release_analyst"] = [
        call("delivery.get_case"),
        final(summary="nothing", recommendation="insufficient_evidence"),
    ]
    r = client.post(
        f"/v1/projects/{project_b.id}/agent-executions",
        headers=auth(other_user.id),
        json={"agent_id": "release_analyst", "input": {"case_id": case["id"]}},
    )
    run_until_settled(registry(), r.json()["run_id"])
    result = client.get(
        f"/v1/projects/{project_b.id}/agent-executions/{r.json()['execution_id']}", headers=auth(other_user.id)
    ).json()
    assert result["actions"][0]["error_code"] == "CASE_NOT_FOUND"
    assert client.get(f"{base(project)}/cases/{case['id']}", headers=auth(other_user.id)).status_code in (403, 404)
