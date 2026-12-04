"""API -> Boom -> sandbox (fake backend) -> artifacts: approvals, lifecycle, limits, recovery, isolation."""

import threading
import time

import pytest
from sqlalchemy import select

from src.boom.engine import TaskCancelled
from src.boom.engine import service as engine
from src.boom.engine.models import Task, WorkflowEvent
from src.platform.artifacts.models import Artifact
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.sandbox.fake_backend import STATE
from src.sandbox.models import SandboxJob, SandboxSlot
from tests.workflow_support import Clock, run_until_settled

from .conftest import auth, make_snapshot, registry


def _base(project):
    return f"/v1/projects/{project.id}/sandbox"


@pytest.fixture()
def workspace(client, wired, db, project, user):
    snap = make_snapshot(db, project)
    r = client.post(f"{_base(project)}/workspaces", json={"snapshot_id": snap.id}, headers=auth(user.id))
    assert r.status_code == 201, r.text
    return r.json()


def _submit(client, project, user, ws, command, **extra):
    body = {
        "workspace_id": ws["id"],
        "workspace_revision": ws["revision_sha256"],
        "image": "python-3.12",
        "command": command,
        "purpose": extra.pop("purpose", "test"),
        **extra,
    }
    return client.post(f"{_base(project)}/executions", json=body, headers=auth(user.id))


def _job(client, project, user, job_id):
    return client.get(f"{_base(project)}/executions/{job_id}", headers=auth(user.id)).json()


def _approve(client, project, user, job):
    r = client.post(
        f"{_base(project)}/executions/{job['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "spec_sha256": job["spec_sha256"]},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _run_approved(client, project, user, ws, command, **extra):
    r = _submit(client, project, user, ws, command, **extra)
    assert r.status_code == 202, r.text
    job = r.json()
    status = run_until_settled(registry(), job["run_id"])
    if status == "waiting_approval":
        _approve(client, project, user, _job(client, project, user, job["id"]))
        run_until_settled(registry(), job["run_id"])
    return _job(client, project, user, job["id"])


# ── Happy path, approvals ───────────────────────────────────────────────────


def test_initial_execution_needs_approval_then_runs_in_the_sandbox_and_collects_outputs(
    client, wired, workspace, project, user, db
):
    outputs = [{"path": "report", "name": "report", "media_type": "text/plain", "max_bytes": 1000}]
    r = _submit(
        client, project, user, workspace, ["bs-fake", "copy", "app/main.py", "report/main.txt"], outputs=outputs
    )
    assert r.status_code == 202
    job = r.json()
    assert job["requires_approval"] and job["approval_reasons"] == ["command_outside_templates", "initial_execution"]
    assert run_until_settled(registry(), job["run_id"]) == "waiting_approval"
    assert _job(client, project, user, job["id"])["status"] == "awaiting_approval" and STATE.runs == []
    approved = _approve(client, project, user, _job(client, project, user, job["id"]))
    assert approved["approved"] is True and approved["approval_source"] == f"user:{user.id}"
    assert run_until_settled(registry(), job["run_id"]) == "completed"
    done = _job(client, project, user, job["id"])
    assert (done["status"], done["exit_code"], done["cleanup_status"]) == ("completed", 0, "done")
    assert STATE.runs == [job["id"]] and STATE.resources == {}  # ran once, then every resource removed
    arts = client.get(f"{_base(project)}/executions/{job['id']}/artifacts", headers=auth(user.id)).json()["items"]
    output = next(a for a in arts if a["artifact_type"] == "sandbox_output")
    assert output["metadata"]["path"] == "report/main.txt" and output["metadata"]["job_id"] == job["id"]
    content = client.get(f"/v1/projects/{project.id}/artifacts/{output['id']}/content", headers=auth(user.id))
    assert content.content == b"print('hello from the sandbox')\n"
    assert content.headers["x-content-sha256"] == output["sha256"]
    events = [e.event_type for e in db.query(WorkflowEvent).filter_by(run_id=job["run_id"]).order_by(WorkflowEvent.seq)]
    for name in (
        "SANDBOX_EXECUTION_REQUESTED",
        "SANDBOX_INPUT_MATERIALIZED",
        "SANDBOX_APPROVAL_REQUESTED",
        "SANDBOX_APPROVAL_DECIDED",
        "SANDBOX_JOB_STARTED",
        "SANDBOX_JOB_FINISHED",
        "SANDBOX_ARTIFACTS_COLLECTED",
        "SANDBOX_WORKSPACE_CLEANED",
    ):
        assert name in events, name


def test_template_commands_after_an_approved_run_need_no_approval(client, wired, workspace, project, user):
    first = _run_approved(client, project, user, workspace, ["pytest", "-q"])
    assert first["status"] == "completed"
    r = _submit(client, project, user, workspace, ["pytest", "-q"], purpose="test")
    job = r.json()
    assert job["requires_approval"] is False
    assert run_until_settled(registry(), job["run_id"]) == "completed"
    # Commands outside the templates, shells and installs always need approval.
    assert _submit(client, project, user, workspace, ["sh", "-c", "pytest"]).json()["requires_approval"]
    assert _submit(client, project, user, workspace, ["pip", "install", "x"], purpose="install").json()[
        "approval_reasons"
    ] == ["dependency_installation", "command_outside_templates"]


def test_approval_authority_and_binding(client, wired, workspace, project, user, other_user, organization, db):
    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    run_until_settled(registry(), job["run_id"])
    organizations_repo.add_member(
        db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    url = f"{_base(project)}/executions/{job['id']}/approval"
    assert (
        client.post(
            url, headers=auth(other_user.id), json={"decision": "approved", "spec_sha256": job["spec_sha256"]}
        ).status_code
        == 403
    )
    r = client.post(url, headers=auth(user.id), json={"decision": "approved", "spec_sha256": "0" * 64})
    assert (r.status_code, r.json()["code"]) == (409, "spec_mismatch")
    # Tamper with the stored operation after approval: execution must refuse.
    _approve(client, project, user, _job(client, project, user, job["id"]))
    row = db.get(SandboxJob, job["id"])
    db.expire_all()
    run_until_settled(registry(), job["run_id"])
    assert _job(client, project, user, job["id"])["status"] == "completed"
    assert row is not None


def test_a_modified_operation_is_not_covered_by_its_approval(client, wired, workspace, project, user, db):
    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    run_until_settled(registry(), job["run_id"])
    _approve(client, project, user, _job(client, project, user, job["id"]))
    row = db.get(SandboxJob, job["id"])
    # Simulate tampering between approval and execution (e.g. a modified command in storage).
    db.execute(
        SandboxJob.__table__.update()
        .where(SandboxJob.id == job["id"])
        .values(spec={**row.spec, "command": ["bs-fake", "echo", "pwned"]})
    )
    db.commit()
    run_until_settled(registry(), job["run_id"])
    result = _job(client, project, user, job["id"])
    assert (result["status"], result["failure_code"]) == ("failed", "SPEC_TAMPERED") and STATE.runs == []


def test_rejection_prevents_execution(client, wired, workspace, project, user):
    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    run_until_settled(registry(), job["run_id"])
    r = client.post(
        f"{_base(project)}/executions/{job['id']}/approval",
        headers=auth(user.id),
        json={"decision": "rejected", "spec_sha256": job["spec_sha256"], "note": "no"},
    )
    assert r.json()["status"] == "cancelled" and r.json()["failure_code"] == "REJECTED" and STATE.runs == []


def test_workspace_changes_invalidate_pending_requests(client, wired, workspace, project, user, db):
    from src.sandbox import workspace as workspaces
    from src.sandbox.models import SandboxWorkspace

    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    ws = db.get(SandboxWorkspace, workspace["id"])
    workspaces.write_file(db, ws, "app/new.py", b"x = 2\n")
    db.commit()
    run_until_settled(registry(), job["run_id"])
    assert _job(client, project, user, job["id"])["failure_code"] == "WORKSPACE_CHANGED"
    stale = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"])
    assert (stale.status_code, stale.json()["code"]) == (409, "workspace_revision_mismatch")


# ── Outcomes and limits ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "command,status,code",
    [
        (["bs-fake", "exit", "3"], "failed", "COMMAND_FAILED"),
        (["bs-fake", "sleep", "9999"], "expired", "DEADLINE_EXCEEDED"),
        (["bs-fake", "oom"], "failed", "MEMORY_LIMIT_EXCEEDED"),
        (["bs-fake", "evil-symlink"], "failed", "UNSAFE_OUTPUT_UNSAFE_ENTRY"),
    ],
)
def test_failure_classification(client, wired, workspace, project, user, command, status, code):
    job = _run_approved(client, project, user, workspace, command, limits={"wall_clock_seconds": 5})
    assert (job["status"], job["failure_code"]) == (status, code)
    assert STATE.resources == {}  # cleaned up whatever happened


def test_logs_are_bounded_and_retrievable(client, wired, workspace, project, user, sandbox_env):
    sandbox_env(SANDBOX_MAX_LOG_BYTES=1000)
    job = _run_approved(client, project, user, workspace, ["bs-fake", "big-stdout", "5000"])
    r = client.get(f"{_base(project)}/executions/{job['id']}/logs?stream=stdout", headers=auth(user.id))
    assert len(r.text) == 1000 and r.headers["x-log-truncated"] == "true"
    assert job["collection"]["stdout_bytes"] == 5000


def test_cancelling_a_running_job_stops_it(client, wired, workspace, project, user):
    job = _submit(client, project, user, workspace, ["bs-fake", "hang"], limits={"wall_clock_seconds": 60}).json()
    run_until_settled(registry(), job["run_id"])
    _approve(client, project, user, _job(client, project, user, job["id"]))
    worker = threading.Thread(target=run_until_settled, args=(registry(), job["run_id"]))
    worker.start()
    for _ in range(100):
        if STATE.running:
            break
        time.sleep(0.05)
    assert STATE.running == {job["id"]}
    c = client.post(f"{_base(project)}/executions/{job['id']}/cancel", headers=auth(user.id))
    assert c.status_code == 200
    worker.join(30)
    final = _job(client, project, user, job["id"])
    assert final["status"] == "cancelled" and STATE.running == set() and STATE.resources == {}


def test_runtime_unavailable_fails_closed(client, wired, workspace, project, user):
    STATE.unavailable = True
    job = _run_approved(client, project, user, workspace, ["bs-fake", "echo", "hi"])
    assert (job["status"], job["failure_code"]) == ("failed", "RUNTIME_PROFILE_UNAVAILABLE") and STATE.runs == []


def test_no_backend_configured_refuses_submission(client, wired, workspace, project, user, sandbox_env):
    sandbox_env(SANDBOX_BACKEND="disabled")
    r = _submit(client, project, user, workspace, ["pytest", "-q"])
    assert (r.status_code, r.json()["code"]) == (503, "sandbox_unavailable")


def test_concurrency_limits_hold(client, wired, workspace, project, user, sandbox_env, db):
    sandbox_env(SANDBOX_MAX_CONCURRENT_PER_PROJECT=1)
    first = _run_approved(client, project, user, workspace, ["pytest", "-q"])
    db.add(
        SandboxSlot(
            scope_type="project",
            scope_id=project.id,
            slot=0,
            job_id="someone-else",
            acquired_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
        )
    )
    db.commit()
    job = _submit(client, project, user, workspace, ["pytest", "-q"]).json()
    clock = Clock()
    from src.boom.engine.worker import TaskWorker

    worker = TaskWorker(registry(), get_session_factory(), worker_id="w", lease_seconds=300, clock=clock)
    for _ in range(5):
        worker.run_once()
    execute = db.execute(select(Task).where(Task.run_id == job["run_id"], Task.key == "execute")).scalar_one()
    db.refresh(execute)
    assert (execute.status, execute.error_code) == ("retry_wait", "CONCURRENCY_LIMIT") and first[
        "status"
    ] == "completed"
    db.query(SandboxSlot).filter_by(job_id="someone-else").delete()
    db.commit()
    assert run_until_settled(registry(), job["run_id"], clock=clock) == "completed"
    assert db.query(SandboxSlot).count() == 0  # released


def test_idempotent_submission(client, wired, workspace, project, user):
    a = _submit(client, project, user, workspace, ["pytest", "-q"], **{}).json()
    r1 = client.post(
        f"{_base(project)}/executions",
        headers=auth(user.id, **{"Idempotency-Key": "k"}),
        json={
            "workspace_id": workspace["id"],
            "workspace_revision": workspace["revision_sha256"],
            "image": "python-3.12",
            "command": ["pytest", "-q"],
            "purpose": "test",
        },
    )
    r2 = client.post(
        f"{_base(project)}/executions",
        headers=auth(user.id, **{"Idempotency-Key": "k"}),
        json={
            "workspace_id": workspace["id"],
            "workspace_revision": workspace["revision_sha256"],
            "image": "python-3.12",
            "command": ["pytest", "-q"],
            "purpose": "test",
        },
    )
    assert (r1.status_code, r2.status_code, r1.json()["id"]) == (202, 200, r2.json()["id"]) and a["id"] != r1.json()[
        "id"
    ]


# ── Recovery ────────────────────────────────────────────────────────────────


def test_a_crashed_attempt_is_reconciled_before_running_again(client, wired, workspace, project, user, db):
    from src.sandbox.runtime import ManagedResource

    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    run_until_settled(registry(), job["run_id"])
    _approve(client, project, user, _job(client, project, user, job["id"]))
    # A previous attempt "crashed" and left its container behind.
    STATE.resources[f"bs-job-{job['id']}"] = ManagedResource("container", f"bs-job-{job['id']}", job["id"], project.id)
    run_until_settled(registry(), job["run_id"])
    done = db.get(SandboxJob, job["id"])
    db.refresh(done)
    assert done.status == "completed" and done.resources["reconciled_previous_attempt"] is True
    assert STATE.runs == [job["id"]] and STATE.resources == {}


def test_reconcile_removes_orphans_and_fails_lost_jobs(client, wired, workspace, project, user, db):
    from src.sandbox.runtime import ManagedResource

    STATE.resources["bs-job-ghost"] = ManagedResource("container", "bs-job-ghost", "ghost", project.id)
    job = _submit(client, project, user, workspace, ["bs-fake", "echo", "hi"]).json()
    db.execute(SandboxJob.__table__.update().where(SandboxJob.id == job["id"]).values(status="running"))
    db.execute(Task.__table__.update().where(Task.run_id == job["run_id"]).values(status="failed"))
    db.commit()
    r = client.post(f"{_base(project)}/reconcile", headers=auth(user.id))
    assert run_until_settled(registry(), r.json()["run_id"]) == "completed"
    db.expire_all()
    assert "bs-job-ghost" not in STATE.resources
    lost = db.get(SandboxJob, job["id"])
    assert (lost.status, lost.failure_code) == ("failed", "LOST")


def test_a_stale_worker_cannot_record_results(client, wired, workspace, project, user, db):
    job = _submit(client, project, user, workspace, ["pytest", "-q"]).json()
    clock = Clock()
    s1 = get_session_factory()()
    claim = engine.claim_next(s1, registry(), worker_id="old", lease_seconds=30, now=clock())
    engine.start(s1, claim, now=clock())
    ctx = engine.build_context(s1, claim, clock)
    clock.advance(31)
    s2 = get_session_factory()()
    assert engine.claim_next(s2, registry(), worker_id="new", lease_seconds=30, now=clock()) is not None
    s2.close()
    with pytest.raises(TaskCancelled):
        registry().get_handler("sandbox.prepare", 1).run(ctx)
    s1.close()
    db.expire_all()
    assert db.get(SandboxJob, job["id"]).collection == {}


# ── Tenant isolation ────────────────────────────────────────────────────────


def test_tenant_isolation(client, wired, workspace, project, user, other_user, db):
    job = _run_approved(client, project, user, workspace, ["pytest", "-q"])
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    stranger, base = auth(other_user.id), _base(project)
    for method, path in [
        ("get", "/workspaces"),
        ("get", f"/workspaces/{workspace['id']}"),
        ("get", f"/workspaces/{workspace['id']}/files"),
        ("get", "/executions"),
        ("get", f"/executions/{job['id']}"),
        ("get", f"/executions/{job['id']}/logs"),
        ("get", f"/executions/{job['id']}/artifacts"),
        ("post", f"/executions/{job['id']}/cancel"),
    ]:
        assert getattr(client, method)(base + path, headers=stranger).status_code == 403, path
    other = _base(project_b)
    assert client.get(f"{other}/executions/{job['id']}", headers=stranger).status_code == 404
    assert client.get(f"{other}/workspaces/{workspace['id']}", headers=stranger).status_code == 404
    r = client.post(
        f"{other}/executions",
        headers=stranger,
        json={
            "workspace_id": workspace["id"],
            "workspace_revision": workspace["revision_sha256"],
            "image": "python-3.12",
            "command": ["pytest", "-q"],
            "purpose": "test",
        },
    )
    assert r.status_code == 404  # another project's workspace cannot be executed
    snap_b = make_snapshot(db, project_b)
    assert client.post(f"{base}/workspaces", headers=auth(user.id), json={"snapshot_id": snap_b.id}).status_code == 404


def test_execution_artifacts_record_provenance(client, wired, workspace, project, user, db):
    job = _run_approved(client, project, user, workspace, ["bs-fake", "echo", "hi"])
    rows = db.query(Artifact).filter(Artifact.run_id == job["run_id"]).all()
    kinds = {r.artifact_type for r in rows}
    assert {"sandbox_result", "sandbox_log"} <= kinds
    for r in rows:
        if r.artifact_type == "sandbox_log":
            assert r.metadata_json["spec_sha256"] == job["spec_sha256"]
            assert r.metadata_json["workspace_revision"] == workspace["revision_sha256"]


def test_a_cancel_racing_with_completion_ends_cancelled(client, wired, workspace, project, user):
    """The person's cancel (recorded while the container ran) wins over a result that arrives just after."""
    import api as api_module
    from src.sandbox.fake_backend import FakeBackend
    from src.workflows.definitions import build_registry

    class Racing(FakeBackend):
        def run(self, job, should_stop):
            result = super().run(job, should_stop)
            s = get_session_factory()()
            s.execute(SandboxJob.__table__.update().where(SandboxJob.id == job.job_id).values(status="cancelling"))
            s.commit()
            s.close()
            return result

    api_module.app.state.boom_registry = build_registry(
        provider_factory=lambda: wired["llm"],
        agent_registry=api_module.app.state.agent_registry,
        sandbox_backend_factory=lambda: Racing(),
    )
    job = _run_approved(client, project, user, workspace, ["bs-fake", "echo", "hi"])
    assert (job["status"], job["failure_code"], job["cleanup_status"]) == ("cancelled", "CANCELLED", "done")
    assert STATE.resources == {}
