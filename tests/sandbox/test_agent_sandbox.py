"""Agents use the sandbox only through registered tools, central permissions and operation-bound approvals."""

import pytest
from sqlalchemy import select

import api as api_module
from src.agents.contracts import AgentDefinition, Permission
from src.agents.models import AgentAction, AgentApproval
from src.agents.registry import RegistryError
from src.sandbox import workspace as workspaces
from src.sandbox.fake_backend import STATE
from src.sandbox.models import SandboxJob, SandboxWorkspace
from tests.agents.conftest import Answer, Empty, call, final
from tests.workflow_support import run_until_settled

from .conftest import auth, make_snapshot, registry

TOOLS = ("workspace.list@1", "workspace.read@1", "workspace.write@1", "sandbox.execute@1", "sandbox.inspect@1")


def _agent(**overrides):
    values = dict(
        agent_id="builder_test",
        version=1,
        description="Test builder.",
        capabilities=("build",),
        input_model=Empty,
        output_model=Answer,
        permissions=frozenset({Permission.WORKSPACE_READ, Permission.WORKSPACE_WRITE, Permission.SANDBOX_EXECUTE}),
        tools=TOOLS,
        system_instruction="Build in the sandbox.",
        max_steps=8,
        timeout_seconds=60,
    )
    values.update(overrides)
    return AgentDefinition(**values)


@pytest.fixture()
def builder(wired):
    api_module.app.state.agent_registry.register(_agent())
    return wired["llm"]


@pytest.fixture()
def ws(db, project, user, sandbox_env):
    snap = make_snapshot(db, project)
    w = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    db.commit()
    return w


def _start(client, project, user):
    r = client.post(
        f"/v1/projects/{project.id}/agent-executions", json={"agent_id": "builder_test"}, headers=auth(user.id)
    )
    assert r.status_code == 202, r.text
    return r.json()


def _decide(client, project, user, db, execution_id, decision="approved"):
    db.expire_all()
    pending = db.execute(
        select(AgentApproval).where(AgentApproval.execution_id == execution_id, AgentApproval.status == "pending")
    ).scalar_one()
    r = client.post(
        f"/v1/projects/{project.id}/agent-approvals/{pending.id}/decision",
        headers=auth(user.id),
        json={"decision": decision, "operation_sha256": pending.operation_sha256},
    )
    assert r.status_code == 200, r.text


def _revision(db, ws_id):
    db.expire_all()
    return db.get(SandboxWorkspace, ws_id).revision_sha256


def test_agent_writes_and_executes_only_through_approved_sandbox_operations(client, builder, ws, project, user, db):
    def execute_current(prompt):
        return call(
            "sandbox.execute",
            workspace_id=ws.id,
            workspace_revision=_revision(db, ws.id),
            image="python-3.12",
            command=["bs-fake", "copy", "app/fix.py", "out.py"],
            purpose="build",
            outputs=[{"path": "out.py", "name": "out", "media_type": "text/x-python", "max_bytes": 1000}],
        )

    builder.scripts["builder_test"] = [
        call("workspace.write", workspace_id=ws.id, path="app/fix.py", content="FIXED = True\n"),
        execute_current,
        final(answer="submitted"),
    ]
    execution = _start(client, project, user)
    assert run_until_settled(registry(), execution["run_id"]) == "waiting_approval"
    assert _revision(db, ws.id) == ws.revision_sha256  # nothing written before approval
    _decide(client, project, user, db, execution["execution_id"])
    assert run_until_settled(registry(), execution["run_id"]) == "waiting_approval"  # now the execute call
    assert db.query(SandboxJob).count() == 0  # no job before the execute approval
    _decide(client, project, user, db, execution["execution_id"])
    assert run_until_settled(registry(), execution["run_id"]) == "completed"
    job = db.query(SandboxJob).one()
    assert job.approval_source == f"agent:{execution['execution_id']}" and job.approved_spec_sha256 == job.spec_sha256
    assert job.spec["command"] == ["bs-fake", "copy", "app/fix.py", "out.py"]
    # The sandbox run needs no second approval: the agent approval bound this exact operation.
    assert run_until_settled(registry(), job.run_id) == "completed"
    db.refresh(job)
    assert job.status == "completed" and STATE.runs == [job.id] and len(job.output_artifact_ids) == 1


def test_rejected_execution_never_reaches_the_sandbox(client, builder, ws, project, user, db):
    builder.scripts["builder_test"] = [
        call(
            "sandbox.execute",
            workspace_id=ws.id,
            workspace_revision=ws.revision_sha256,
            image="python-3.12",
            command=["bs-fake", "echo", "hi"],
            purpose="run",
        ),
        final(answer="done"),
    ]
    execution = _start(client, project, user)
    run_until_settled(registry(), execution["run_id"])
    _decide(client, project, user, db, execution["execution_id"], decision="rejected")
    assert run_until_settled(registry(), execution["run_id"]) == "completed"
    assert db.query(SandboxJob).count() == 0 and STATE.runs == []


def test_a_workspace_change_after_approval_invalidates_the_execution(client, builder, ws, project, user, db):
    builder.scripts["builder_test"] = [
        call(
            "sandbox.execute",
            workspace_id=ws.id,
            workspace_revision=ws.revision_sha256,
            image="python-3.12",
            command=["bs-fake", "echo", "hi"],
            purpose="run",
        ),
        final(answer="done"),
    ]
    execution = _start(client, project, user)
    run_until_settled(registry(), execution["run_id"])
    live = db.get(SandboxWorkspace, ws.id)
    workspaces.write_file(db, live, "sneaky.py", b"import os\n")  # content changes after the person approved
    db.commit()
    _decide(client, project, user, db, execution["execution_id"])
    run_until_settled(registry(), execution["run_id"])
    db.expire_all()
    action = db.query(AgentAction).filter_by(execution_id=execution["execution_id"]).order_by(AgentAction.seq).first()
    assert action.error_code == "WORKSPACE_REVISION_MISMATCH" and db.query(SandboxJob).count() == 0


def test_agents_cannot_reach_another_projects_workspace(client, builder, project, user, other_user, db, sandbox_env):
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations as organizations_repo
    from src.platform.repositories import projects as projects_repo

    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    foreign = workspaces.create_from_snapshot(
        db,
        organization_id=org_b.id,
        project_id=project_b.id,
        snapshot_id=make_snapshot(db, project_b).id,
        actor_id=other_user.id,
    )
    db.commit()
    builder.scripts["builder_test"] = [call("workspace.list", workspace_id=foreign.id), final(answer="x")]
    execution = _start(client, project, user)
    run_until_settled(registry(), execution["run_id"])
    db.expire_all()
    action = db.query(AgentAction).filter_by(execution_id=execution["execution_id"]).first()
    assert action.error_code == "WORKSPACE_NOT_FOUND" and "app/main.py" not in str(action.observation)


def test_sandbox_permissions_are_enforced_by_the_registry(wired):
    agents = api_module.app.state.agent_registry
    with pytest.raises(RegistryError, match="lacks permissions"):
        agents.register(_agent(agent_id="no_exec", permissions=frozenset({Permission.WORKSPACE_READ})))
    for ref in ("workspace.write@1", "sandbox.execute@1"):
        tool = agents.tools.get(ref)
        assert tool.requires_approval and tool.mutating and not tool.external_side_effects
    for ref in ("workspace.list@1", "workspace.read@1", "sandbox.inspect@1"):
        assert not agents.tools.get(ref).mutating
    from src.agents.contracts import UNAVAILABLE_PERMISSIONS

    assert Permission.EXECUTE_COMMANDS in UNAVAILABLE_PERMISSIONS  # direct host execution stays unavailable
    assert Permission.MODIFY_PROJECT_FILES in UNAVAILABLE_PERMISSIONS
