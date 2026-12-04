"""
API -> Boom -> Assembly Sandbox (fake runtime + harness emulator) -> checks -> evidence -> gate -> report.
Approvals, cancellation, recovery, fencing, tenancy, waivers, comparisons and the Quality Analyst agent.
"""

import json

import pytest
from sqlalchemy import select

from src.agents.models import AgentAction
from src.boom.engine import TaskCancelled
from src.boom.engine import service as engine
from src.boom.engine.models import WorkflowEvent, WorkflowRun
from src.platform.artifacts.models import Artifact
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.models.audit_log import AuditLog
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.usage.models import UsageLedgerEntry
from src.quality.models import QualityCheck, QualityFinding, QualityRun
from src.sandbox.fake_backend import STATE
from src.sandbox.models import SandboxJob, SandboxWorkspace
from tests.agents.conftest import call, final
from tests.workflow_support import run_until_settled

from .conftest import PY_REPO, auth, base, drive, junit, make_snapshot, registry


def _start(client, project, user, body, **headers):
    r = client.post(f"{base(project)}/runs", json=body, headers=auth(user.id, **headers))
    assert r.status_code in (200, 202), r.text
    return r.json()


def _get(client, project, user, path):
    r = client.get(f"{base(project)}{path}", headers=auth(user.id))
    assert r.status_code == 200, r.text
    return r.json()


def _approve(client, project, user, run):
    plan = _get(client, project, user, f"/runs/{run['id']}/plan")
    r = client.post(
        f"{base(project)}/runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _verify(client, project, user, body, *, approve=True):
    run = _start(client, project, user, body)
    status = drive(registry(), run["run_id"])
    if status == "awaiting_approval" and approve:
        _approve(client, project, user, run)
        status = drive(registry(), run["run_id"])
    return _get(client, project, user, f"/runs/{run['id']}"), status


def _checks(client, project, user, run):
    return {c["check_id"]: c for c in _get(client, project, user, f"/runs/{run['id']}/checks")["items"]}


@pytest.fixture()
def snapshot(db, project):
    return make_snapshot(db, project, PY_REPO)


# ── end to end ───────────────────────────────────────────────────────────────


def test_standard_run_end_to_end_passes_only_with_complete_evidence(
    client, emulator, advisory_db, snapshot, project, user, db
):
    run, status = _verify(client, project, user, {"snapshot_id": snapshot.id, "profile": "standard"})
    assert status == "completed" and run["status"] == "completed", run
    checks = _checks(client, project, user, run)
    assert checks["build"]["status"] == "passed" and checks["build"]["sandbox_job_id"]
    assert checks["tests"]["status"] == "passed" and checks["tests"]["metrics"]["passed"] == 1
    assert checks["lint"]["status"] == checks["format"]["status"] == checks["typecheck"]["status"] == "passed"
    # requests==2.31.0 matches the synthetic HIGH advisory: a verified scanner result that blocks the gate.
    deps = _get(client, project, user, f"/runs/{run['id']}/dependencies")
    assert deps["check"]["status"] == "completed"
    vuln = [f for f in deps["findings"] if f["rule"] == "dependency.known_vulnerability"]
    assert len(vuln) == 1 and vuln[0]["evidence"]["advisory_id"] == "BSQ-SYNTH-0001"
    assert vuln[0]["evidence"]["feed_version"] == "test-2026.12" and vuln[0]["kind"] == "scanner_result"
    gate = _get(client, project, user, f"/runs/{run['id']}/gate")["current"]
    assert gate["outcome"] == "FAIL" and gate["decision"]["blocking_findings_total"] == 1
    assert gate["decision"]["score"]["authoritative"] is False
    # Every execution ran in the sandbox, with the hardened-profile record and bounded artifacts as evidence.
    jobs = db.execute(select(SandboxJob).where(SandboxJob.project_id == project.id)).scalars().all()
    assert {j.purpose for j in jobs} == {"build", "test", "lint", "typecheck"}
    assert all(j.approval_source == f"quality_plan:{run['id']}" and j.cleanup_status == "done" for j in jobs)
    assert all(j.spec["network"]["mode"] == "none" for j in jobs)
    evidence = _get(client, project, user, f"/runs/{run['id']}/evidence")["items"]
    assert {"sandbox_log", "sandbox_output", "analysis_output", "report"} <= {e["kind"] for e in evidence}
    # Reports in both formats, hash-verified through the artifact registry.
    r = client.get(f"{base(project)}/runs/{run['id']}/report?format=json", headers=auth(user.id))
    doc = r.json()
    assert doc["gate"]["outcome"] == "FAIL" and doc["input"]["revision_sha256"] == run["revision_sha256"]
    assert set(doc["classification"]) >= {"verified_facts", "static_indicators", "inferences", "missing_evidence"}
    art = db.get(Artifact, r.headers["X-Report-Artifact-Id"])
    assert art.sha256 == r.headers["X-Report-Sha256"] and art.artifact_type == "quality_report"
    md = client.get(f"{base(project)}/runs/{run['id']}/report?format=markdown", headers=auth(user.id))
    assert md.headers["content-type"].startswith("text/markdown") and "Gate: FAIL" in md.text
    # Ordered events, the verification workspace retired, resources accounted.
    events = [
        e.event_type
        for e in db.execute(
            select(WorkflowEvent).where(WorkflowEvent.run_id == run["run_id"]).order_by(WorkflowEvent.seq)
        ).scalars()
    ]
    order = [
        "QUALITY_RUN_REQUESTED",
        "QUALITY_INPUT_VERIFIED",
        "QUALITY_PLAN_CREATED",
        "QUALITY_APPROVAL_REQUESTED",
        "QUALITY_APPROVAL_DECIDED",
        "QUALITY_EXECUTION_SUBMITTED",
        "QUALITY_EVIDENCE_AGGREGATED",
        "QUALITY_GATE_DECIDED",
        "QUALITY_REPORT_GENERATED",
        "QUALITY_CLEANED",
    ]
    assert [e for e in events if e in order and events.index(e) == events.index(e)] and all(
        events.index(a) < events.index(b) for a, b in zip(order, order[1:], strict=False)
    )
    db.expire_all()
    q = db.get(QualityRun, run["id"])
    assert db.get(SandboxWorkspace, q.verification_workspace_id).status == "cleaned"
    assert q.resources["sandbox_jobs"] == 5 and q.resources["cleanup"] == "done"


def test_quick_profile_passes_when_every_required_check_is_verified(client, emulator, db, project, user):
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    run, status = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    assert status == "completed"
    gate = _get(client, project, user, f"/runs/{run['id']}/gate")["current"]
    assert gate["outcome"] == "PASS", gate["decision"]["reasons"]
    assert sorted(gate["decision"]["required_checks"]) == ["build", "format", "lint", "secrets"]


def test_missing_advisory_database_makes_the_run_incomplete_not_clean(client, emulator, snapshot, project, user):
    run, _ = _verify(client, project, user, {"snapshot_id": snapshot.id, "profile": "standard"})
    deps = _get(client, project, user, f"/runs/{run['id']}/dependencies")["check"]
    assert deps["status"] == "incomplete" and deps["reason_code"] == "SCAN_INCOMPLETE"
    assert all(r["result"] == "unknown" for r in deps["details"]["results"])
    gate = _get(client, project, user, f"/runs/{run['id']}/gate")["current"]
    assert gate["outcome"] == "INCOMPLETE"
    assert "dependency_vulnerabilities" in gate["decision"]["checks_without_evidence"]


def test_missing_tools_and_reports_never_pass(client, emulator, db, project, user):
    emulator.scripts["typecheck.mypy"] = {"status": "tool_unavailable", "tool": {"name": "mypy"}}
    emulator.scripts["lint.ruff"] = lambda params, inputs: None  # harness wrote no report
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "standard"})
    checks = _checks(client, project, user, run)
    assert checks["typecheck"]["status"] == "not_supported" and checks["typecheck"]["reason_code"] == "TOOL_UNAVAILABLE"
    assert checks["lint"]["status"] == "error" and checks["lint"]["reason_code"] == "REPORT_MISSING"
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "INCOMPLETE"


def test_test_failures_fail_the_gate_and_are_reported_with_evidence(client, emulator, db, project, user):
    emulator.scripts["tests.pytest"] = (
        {"status": "ran", "tool": {"name": "pytest"}, "exit_code": 1, "junit": "junit.xml"},
        {
            "quality/junit.xml": junit(
                [
                    ("t.test_a", "test_ok", "passed"),
                    ("t.test_a", "test_bad", "failed"),
                    ("t.test_a", "test_skip", "skipped"),
                ]
            )
        },
    )
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    tests = _get(client, project, user, f"/runs/{run['id']}/tests")
    assert tests["status"] == "failed" and tests["metrics"]["failed"] == 1 and tests["metrics"]["skipped"] == 1
    assert [c["id"] for c in tests["cases"] if c["outcome"] == "failed"] == ["t.test_a::test_bad"]
    # tests is optional in Quick: a failure is reported, the gate rules decide (required checks pass).
    gate = _get(client, project, user, f"/runs/{run['id']}/gate")["current"]
    assert gate["outcome"] == "PASS"
    run2, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "standard"})
    assert _get(client, project, user, f"/runs/{run2['id']}/gate")["current"]["outcome"] in ("FAIL",)


def test_sandbox_timeout_is_recorded_as_timed_out(client, emulator, db, project, user):
    emulator.scripts["build.python"] = "hang"  # the fake runtime runs it until the wall-clock deadline
    r = client.put(
        f"{base(project)}/policies/profile_override",
        headers=auth(user.id),
        json={"document": {"limits": {"wall_clock_seconds": 1}}},
    )
    assert r.status_code == 201
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    build = _checks(client, project, user, run)["build"]
    assert build["status"] == "timed_out" and build["reason_code"] == "DEADLINE_EXCEEDED"
    assert run["resources"]["cleanup"] == "done"
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "INCOMPLETE"


# ── approvals ────────────────────────────────────────────────────────────────


def test_plan_approval_is_bound_to_the_exact_plan_and_needs_an_admin(
    client, emulator, snapshot, project, user, other_user, db
):
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    assert drive(registry(), run["run_id"]) == "awaiting_approval"
    plan = _get(client, project, user, f"/runs/{run['id']}/plan")
    assert plan["requires_approval"] and "initial_execution" in plan["approval_reasons"]
    assert all(e["harness"]["source"] and len(e["harness"]["sha256"]) == 64 for e in plan["executions"])
    assert all(e["network"] == "none" for e in plan["executions"])
    bad = client.post(
        f"{base(project)}/runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": "0" * 64},
    )
    assert bad.status_code == 409 and bad.json()["code"] == "plan_mismatch"
    organizations_repo.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    member = client.post(
        f"{base(project)}/runs/{run['id']}/approval",
        headers=auth(other_user.id),
        json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
    )
    assert member.status_code == 403
    assert not db.execute(select(SandboxJob).where(SandboxJob.project_id == project.id)).first()  # nothing ran
    _approve(client, project, user, run)
    assert drive(registry(), run["run_id"]) == "completed"
    assert db.query(AuditLog).filter_by(action="quality.plan.approved").count() == 1


def test_rejected_plan_blocks_the_gate_and_nothing_executes(client, emulator, snapshot, project, user, db):
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    drive(registry(), run["run_id"])
    plan = _get(client, project, user, f"/runs/{run['id']}/plan")
    r = client.post(
        f"{base(project)}/runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "rejected", "plan_sha256": plan["plan_sha256"], "note": "not now"},
    )
    assert r.status_code == 200 and r.json()["status"] == "failed"
    drive(registry(), run["run_id"])
    gate = _get(client, project, user, f"/runs/{run['id']}/gate")["current"]
    assert gate["outcome"] == "BLOCKED" and gate["trigger"] == "rejected"
    assert not STATE.runs  # the fake runtime never started anything


def test_a_tampered_plan_is_not_executed(client, emulator, snapshot, project, user, db):
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    drive(registry(), run["run_id"])
    _approve(client, project, user, run)
    db.expire_all()
    q = db.get(QualityRun, run["id"])
    plan = json.loads(json.dumps(q.plan))
    plan["executions"][0]["request"]["command"] = ["python", "-c", "print('swapped')"]
    q.plan = plan
    db.commit()
    drive(registry(), run["run_id"])
    checks = _checks(client, project, user, run)
    assert {c["reason_code"] for c in checks.values() if c["family"] in ("build", "tests", "lint")} == {
        "PLAN_APPROVAL_MISMATCH"
    }
    assert not STATE.runs
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "BLOCKED"


def test_no_sandbox_configured_blocks_execution_checks(client, wired, snapshot, project, user, sandbox_env):
    sandbox_env(SANDBOX_BACKEND="disabled")
    run, status = _verify(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    assert status == "completed"
    checks = _checks(client, project, user, run)
    assert checks["build"]["status"] == "blocked" and checks["build"]["reason_code"] == "SANDBOX_UNAVAILABLE"
    assert checks["secrets"]["status"] == "completed"  # static analysis still runs
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "BLOCKED"


# ── immutable inputs ─────────────────────────────────────────────────────────


def test_workspace_input_is_frozen_at_the_requested_revision(client, emulator, db, project, user):
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    ws = client.post(
        f"/v1/projects/{project.id}/sandbox/workspaces", json={"snapshot_id": snap.id}, headers=auth(user.id)
    ).json()
    stale = client.post(
        f"{base(project)}/runs",
        headers=auth(user.id),
        json={"workspace_id": ws["id"], "workspace_revision": "a" * 64, "profile": "quick"},
    )
    assert stale.status_code == 409 and stale.json()["code"] == "workspace_revision_mismatch"
    run = _start(
        client,
        project,
        user,
        {"workspace_id": ws["id"], "workspace_revision": ws["revision_sha256"], "profile": "quick"},
    )
    # The user's workspace changes after the run started: the run keeps verifying the requested revision.
    from src.sandbox import workspace as workspaces

    live = db.get(SandboxWorkspace, ws["id"])
    workspaces.write_file(db, live, "app/main.py", b"def add(:\n")
    db.commit()
    assert live.revision_sha256 != ws["revision_sha256"]
    drive(registry(), run["run_id"])
    _approve(client, project, user, run)
    assert drive(registry(), run["run_id"]) == "completed"
    final_run = _get(client, project, user, f"/runs/{run['id']}")
    assert final_run["revision_sha256"] == ws["revision_sha256"] and final_run["input"]["kind"] == "workspace"
    jobs = db.execute(select(SandboxJob).where(SandboxJob.project_id == project.id)).scalars().all()
    assert jobs and all(j.workspace_revision_sha256 == ws["revision_sha256"] for j in jobs)
    assert all(j.workspace_id != ws["id"] for j in jobs)  # a private verification copy, never the live workspace


def test_tampered_input_blocks_the_run(client, emulator, snapshot, project, user, db):
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    q = db.get(QualityRun, run["id"])
    q.revision_sha256 = "f" * 64
    db.commit()
    assert drive(registry(), run["run_id"]) == "failed"
    final_run = _get(client, project, user, f"/runs/{run['id']}")
    assert final_run["status"] == "failed" and final_run["failure_code"] == "INPUT_INTEGRITY_FAILED"
    assert final_run["gate_outcome"] == "BLOCKED"


# ── cancellation, recovery, fencing ──────────────────────────────────────────


def test_cancellation_stops_sandbox_jobs(client, emulator, snapshot, project, user, db):
    import threading
    import time

    emulator.scripts["build.python"] = "hang"
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    drive(registry(), run["run_id"])
    _approve(client, project, user, run)
    worker = threading.Thread(target=drive, args=(registry(), run["run_id"]))
    worker.start()
    for _ in range(200):
        if STATE.running:
            break
        time.sleep(0.05)
    assert STATE.running  # the build container is "running" in the sandbox
    r = client.post(f"{base(project)}/runs/{run['id']}/cancel", headers=auth(user.id))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    worker.join(60)
    drive(registry(), run["run_id"])
    db.expire_all()
    jobs = db.execute(select(SandboxJob).where(SandboxJob.project_id == project.id)).scalars().all()
    assert jobs and all(j.status in ("cancelled", "failed", "completed") for j in jobs)
    assert STATE.running == set() and STATE.resources == {}  # nothing left in the runtime
    assert client.post(f"{base(project)}/runs/{run['id']}/cancel", headers=auth(user.id)).status_code == 409
    assert _get(client, project, user, f"/runs/{run['id']}")["gate_outcome"] is None  # never a PASS


def test_a_missed_wakeup_is_recovered_by_reconcile(client, emulator, snapshot, project, user, db, monkeypatch):
    from src.workflows import quality as qg

    monkeypatch.setattr(qg, "wake", lambda *a, **k: False)  # simulate a crash between commit and wake-up
    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    drive(registry(), run["run_id"])
    _approve(client, project, user, run)
    from src.boom.engine.worker import TaskWorker

    worker = TaskWorker(registry(), get_session_factory(), worker_id="w", lease_seconds=300)
    for _ in range(100):  # run everything claimable, including the child sandbox runs
        if not worker.run_once():
            break
    db.expire_all()
    assert db.get(WorkflowRun, run["run_id"]).status == "waiting_approval"  # families parked, jobs finished
    assert all(j.status == "completed" for j in db.execute(select(SandboxJob)).scalars())
    monkeypatch.undo()
    r = client.post(f"{base(project)}/reconcile", headers=auth(user.id))
    assert r.status_code == 200 and r.json()["woken"]
    assert drive(registry(), run["run_id"]) == "completed"


def test_a_stale_worker_cannot_record_check_results(client, emulator, snapshot, project, user, db):
    from tests.workflow_support import Clock

    run = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    clock = Clock()
    s1 = get_session_factory()()
    claim = engine.claim_next(s1, registry(), worker_id="old", lease_seconds=30, now=clock())
    assert claim is not None
    engine.start(s1, claim, now=clock())
    ctx = engine.build_context(s1, claim, clock)
    clock.advance(31)
    s2 = get_session_factory()()
    assert engine.claim_next(s2, registry(), worker_id="new", lease_seconds=30, now=clock()) is not None
    s2.close()
    with pytest.raises(TaskCancelled):
        registry().get_handler("quality.init", 1).run(ctx)
    s1.close()
    assert _get(client, project, user, f"/runs/{run['id']}")["status"] == "queued"


# ── tenancy ──────────────────────────────────────────────────────────────────


def test_tenant_isolation(client, emulator, snapshot, project, user, other_user, db):
    run, _ = _verify(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    stranger = auth(other_user.id)
    for path in ("", "/checks", "/findings", "/gate", "/report", "/evidence", "/tests", "/secrets", "/plan"):
        assert client.get(f"{base(project)}/runs/{run['id']}{path}", headers=stranger).status_code == 403, path
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    for path in ("", "/checks", "/findings", "/gate", "/report", "/evidence"):
        assert client.get(f"{base(project_b)}/runs/{run['id']}{path}", headers=stranger).status_code == 404, path
    # Another project's snapshot cannot be verified, and its artifacts are not reachable.
    r = client.post(f"{base(project_b)}/runs", json={"snapshot_id": snapshot.id}, headers=stranger)
    assert r.status_code == 404
    rep = db.execute(select(Artifact).where(Artifact.artifact_type == "quality_report")).scalars().first()
    assert client.get(f"/v1/projects/{project_b.id}/artifacts/{rep.id}", headers=stranger).status_code == 404
    fp = db.execute(select(QualityFinding.fingerprint)).scalars().first()
    if fp:
        assert (
            client.put(
                f"{base(project_b)}/findings/{fp}/suppression",
                headers=stranger,
                json={"status": "suppressed", "reason": "not ours at all"},
            ).status_code
            == 404
        )
    other = client.get(f"{base(project_b)}/compare?base={run['id']}&head={run['id']}", headers=stranger)
    assert other.status_code == 404


# ── findings lifecycle and waivers ───────────────────────────────────────────

SECRET_REPO = {
    **{k: v for k, v in PY_REPO.items() if k != "requirements.txt"},
    "app/settings.py": 'AWS_KEY = "AKIAABCDEFGHIJKLMNOP"\n',
}


def test_secret_findings_are_redacted_and_waivers_need_admin_reason_and_audit(
    client, emulator, db, project, user, other_user
):
    snap = make_snapshot(db, project, SECRET_REPO)
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    secrets = _get(client, project, user, f"/runs/{run['id']}/secrets")
    hit = [f for f in secrets["findings"] if f["rule"] == "secret.aws_access_key_id"][0]
    assert hit["path"] == "app/settings.py" and hit["line_start"] == 1 and hit["evidence"]["value"] == "[redacted]"
    blob = json.dumps(_get(client, project, user, f"/runs/{run['id']}/findings"))
    report = client.get(f"{base(project)}/runs/{run['id']}/report?format=markdown", headers=auth(user.id)).text
    events = json.dumps([e.payload for e in db.query(WorkflowEvent).all()])
    for text in (blob, report, events):
        assert "AKIAABCDEFGHIJKLMNOP" not in text
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "FAIL"
    fp = hit["fingerprint"]
    organizations_repo.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    url = f"{base(project)}/findings/{fp}/suppression"
    assert (
        client.put(
            url, headers=auth(other_user.id), json={"status": "suppressed", "reason": "test fixture key"}
        ).status_code
        == 403
    )
    assert client.put(url, headers=auth(user.id), json={"status": "suppressed", "reason": "short"}).status_code == 422
    ok = client.put(url, headers=auth(user.id), json={"status": "suppressed", "reason": "Rotated test key, revoked."})
    assert ok.status_code == 200 and ok.json()["suppression"] == "suppressed"
    assert db.query(AuditLog).filter_by(action="quality.finding.suppressed").count() == 1
    re = client.post(f"{base(project)}/runs/{run['id']}/gate/evaluate", headers=auth(user.id))
    assert re.status_code == 200 and re.json()["current"]["outcome"] == "PASS"
    history = _get(client, project, user, f"/runs/{run['id']}/gate")["history"]
    assert [g["trigger"] for g in history] == ["automatic", "re_evaluation"]
    # The suppression carries into the next run of the same input.
    run2, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    f2 = [f for f in _get(client, project, user, f"/runs/{run2['id']}/secrets")["findings"] if f["fingerprint"] == fp][
        0
    ]
    assert f2["state"] == "suppressed"
    assert _get(client, project, user, f"/runs/{run2['id']}/gate")["current"]["outcome"] == "PASS"
    client.delete(url, headers=auth(user.id))
    assert (
        client.post(f"{base(project)}/runs/{run2['id']}/gate/evaluate", headers=auth(user.id)).json()["current"][
            "outcome"
        ]
        == "FAIL"
    )


def test_critical_findings_cannot_be_accepted_as_risk(client, emulator, db, project, user):
    repo = {
        **{k: v for k, v in PY_REPO.items() if k != "requirements.txt"},
        "deploy/key.txt": "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n",
    }
    snap = make_snapshot(db, project, repo)
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    crit = [
        f for f in _get(client, project, user, f"/runs/{run['id']}/secrets")["findings"] if f["severity"] == "critical"
    ][0]
    r = client.put(
        f"{base(project)}/findings/{crit['fingerprint']}/suppression",
        headers=auth(user.id),
        json={"status": "accepted_risk", "reason": "we like living dangerously"},
    )
    assert r.status_code == 422 and r.json()["code"] == "waiver_not_allowed"


def test_findings_lifecycle_and_comparison(client, emulator, db, project, user):
    snap1 = make_snapshot(db, project, SECRET_REPO)
    run1, _ = _verify(client, project, user, {"snapshot_id": snap1.id, "profile": "quick"})
    fixed = {**SECRET_REPO, "app/settings.py": "import os\nAWS_KEY = os.environ['AWS_KEY']\n"}
    snap2 = make_snapshot(db, project, fixed)
    run2, _ = _verify(client, project, user, {"snapshot_id": snap2.id, "profile": "quick"})
    again, _ = _verify(client, project, user, {"snapshot_id": snap1.id, "profile": "quick"})
    states = {f["state"] for f in _get(client, project, user, f"/runs/{again['id']}/secrets")["findings"]}
    assert states == {"existing"}
    cmp = _get(client, project, user, f"/compare?base={run1['id']}&head={run2['id']}")
    assert cmp["comparable"] and [f["rule"] for f in cmp["findings"]["resolved"]] == ["secret.aws_access_key_id"]
    # If the later run did not run the check conclusively, nothing is claimed as resolved.
    db.expire_all()
    c = db.execute(
        select(QualityCheck).where(QualityCheck.quality_run_id == run2["id"], QualityCheck.check_id == "secrets")
    ).scalar_one()
    c.status = "error"
    db.commit()
    cmp = _get(client, project, user, f"/compare?base={run1['id']}&head={run2['id']}")
    assert not cmp["findings"]["resolved"] and cmp["findings"]["not_reverified"]


def test_flaky_tests_are_signalled_from_repeat_evidence(client, emulator, db, project, user):
    snap = make_snapshot(db, project, {k: v for k, v in PY_REPO.items() if k != "requirements.txt"})
    run1, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    emulator.scripts["tests.pytest"] = (
        {"status": "ran", "tool": {"name": "pytest"}, "exit_code": 1, "junit": "junit.xml"},
        {"quality/junit.xml": junit([("tests.test_main", "test_add", "failed")])},
    )
    run2, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    tests = _get(client, project, user, f"/runs/{run2['id']}/tests")
    assert tests["flaky_signals"] == ["tests.test_main::test_add"]


def test_idempotent_start(client, emulator, snapshot, project, user):
    a = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"}, **{"Idempotency-Key": "k1"})
    b = _start(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"}, **{"Idempotency-Key": "k1"})
    assert a["id"] == b["id"]
    c = client.post(
        f"{base(project)}/runs",
        json={"snapshot_id": snapshot.id, "profile": "standard"},
        headers=auth(user.id, **{"Idempotency-Key": "k1"}),
    )
    assert c.status_code == 409


def test_profiles_capabilities_and_policies(client, emulator, project, user, db):
    profiles = _get(client, project, user, "/profiles")["items"]
    assert {p["key"] for p in profiles} == {"quick@1", "standard@1", "comprehensive@1"}
    caps = _get(client, project, user, "/capabilities")
    assert caps["advisory_database"]["available"] is False and caps["sandbox_available"] is True
    bad = client.put(
        f"{base(project)}/policies/architecture",
        headers=auth(user.id),
        json={
            "document": {
                "schema": "buildsphere.architecture-policy/1",
                "version": "1",
                "rules": [{"id": "x", "type": "forbidden_import"}],
            }
        },
    )
    assert bad.status_code == 422
    good = client.put(
        f"{base(project)}/policies/architecture",
        headers=auth(user.id),
        json={
            "document": {
                "schema": "buildsphere.architecture-policy/1",
                "version": "1",
                "rules": [{"id": "no-cycles", "type": "no_cycles"}],
            }
        },
    )
    assert good.status_code == 201 and good.json()["version"] == 1
    assert _get(client, project, user, "/policies/architecture")["version"] == 1
    assert db.query(AuditLog).filter_by(action="quality.policy.architecture.updated").count() == 1
    unknown = client.post(
        f"{base(project)}/runs",
        json={"snapshot_id": "x", "profile": "standard", "profile_version": 9},
        headers=auth(user.id),
    )
    assert unknown.status_code == 422


def test_comprehensive_profile_runs_api_migration_and_accessibility_checks(
    client, emulator, advisory_db, db, project, user
):
    repo = {
        **{k: v for k, v in PY_REPO.items() if k != "requirements.txt"},
        "alembic.ini": "[alembic]\nscript_location = migrations\n",
        "migrations/versions/a1_init.py": "revision = 'a1'\ndown_revision = None\n",
        "migrations/versions/b2_next.py": "revision = 'b2'\ndown_revision = 'a1'\n",
        "app/api.py": "from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/items')\ndef items():\n"
        "    return []\n",
        "web/index.html": "<html lang='en'><head><title>x</title></head><body><img src='a.png'></body></html>\n",
    }
    snap = make_snapshot(db, project, repo)
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "comprehensive"})
    checks = _checks(client, project, user, run)
    assert checks["migrations_static"]["status"] == "completed"
    assert checks["migrations_runtime"]["status"] == "passed"
    assert checks["migrations_runtime"]["details"]["database"]["disposable"] is True
    assert checks["api_contract"]["status"] == "completed" and checks["api_contract"]["details"]["route_count"] == 1
    assert checks["accessibility"]["status"] == "completed"
    assert checks["performance"]["status"] == "completed"
    a11y = _get(client, project, user, f"/runs/{run['id']}/findings?check_id=accessibility")["items"]
    assert [f["rule"] for f in a11y] == ["a11y.img_missing_alt"] and a11y[0]["line_start"] == 1
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "PASS"


# ── agent ────────────────────────────────────────────────────────────────────


def test_quality_analyst_explains_with_evidence_and_cannot_override_the_gate(
    client, wired, emulator, db, project, user
):
    snap = make_snapshot(db, project, SECRET_REPO)
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})

    def explain(gate_outcome):
        def build(prompt):
            db.expire_all()
            finding = next(
                a.observation["findings"][0]
                for a in db.query(AgentAction).all()
                if a.tool_ref == "quality.list_findings@1"
            )
            return final(
                summary="A potential AWS key blocks the gate.",
                gate_outcome=gate_outcome,
                investigation_priorities=[
                    {
                        "title": "Rotate the key",
                        "detail": "Verified detector match.",
                        "evidence": [finding["id"]],
                        "basis": "verified",
                    }
                ],
            )

        return build

    wired["llm"].scripts["quality_analyst"] = [
        call("quality.get_summary"),
        call("quality.list_findings", min_severity="high"),
        explain("PASS"),  # contradicts the deterministic gate: rejected
        explain("FAIL"),
    ]
    r = client.post(
        f"/v1/projects/{project.id}/agent-executions",
        headers=auth(user.id),
        json={"agent_id": "quality_analyst", "input": {"quality_run_id": run["id"]}},
    )
    assert r.status_code == 202, r.text
    run_until_settled(registry(), r.json()["run_id"])
    result = client.get(
        f"/v1/projects/{project.id}/agent-executions/{r.json()['execution_id']}", headers=auth(user.id)
    ).json()
    assert result["status"] == "succeeded", result
    assert [a["status"] for a in result["actions"]] == ["executed", "executed", "invalid", "accepted"]
    assert result["output"]["gate_outcome"] == "FAIL" and result["output"]["changes_gate_decision"] is False
    assert db.query(UsageLedgerEntry).filter_by(run_id=result["run_id"]).count() == 4  # every step metered
    assert _get(client, project, user, f"/runs/{run['id']}/gate")["current"]["outcome"] == "FAIL"


def test_agents_cannot_read_another_projects_quality_run(client, wired, emulator, db, project, user, other_user):
    snap = make_snapshot(db, project, SECRET_REPO)
    run, _ = _verify(client, project, user, {"snapshot_id": snap.id, "profile": "quick"})
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    wired["llm"].scripts["quality_analyst"] = [call("quality.get_summary"), final(summary="nothing")]
    r = client.post(
        f"/v1/projects/{project_b.id}/agent-executions",
        headers=auth(other_user.id),
        json={"agent_id": "quality_analyst", "input": {"quality_run_id": run["id"]}},
    )
    run_until_settled(registry(), r.json()["run_id"])
    result = client.get(
        f"/v1/projects/{project_b.id}/agent-executions/{r.json()['execution_id']}", headers=auth(other_user.id)
    ).json()
    assert result["actions"][0]["error_code"] == "QUALITY_RUN_NOT_FOUND"


def test_quality_tools_are_read_only():
    from src.workflows.agents import build_agent_registry

    tools = build_agent_registry().tools
    quality = [t for t in tools.all() if t.tool_id.startswith("quality.")]
    assert {t.ref for t in quality} == {"quality.get_summary@1", "quality.list_findings@1"}
    for t in quality:
        assert not t.mutating and not t.requires_approval and not t.external_side_effects
        assert {p.value for p in t.permissions} == {"quality.read"}


def test_runs_list_and_boom_run_link(client, emulator, snapshot, project, user, db):
    run, _ = _verify(client, project, user, {"snapshot_id": snapshot.id, "profile": "quick"})
    listed = _get(client, project, user, "/runs")
    assert listed["total"] == 1 and listed["items"][0]["id"] == run["id"]
    assert db.get(WorkflowRun, run["run_id"]).workflow_type == "quality_verification"
