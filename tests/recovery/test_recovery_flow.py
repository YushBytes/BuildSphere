"""
Quality Guardian finding -> recovery case -> diagnosis -> proposal -> exact approval -> sandbox application ->
new revision -> Quality Guardian verification -> comparison -> outcome -> report, plus failure, regression,
rollback, approvals, cancellation, recovery, fencing and tenancy. Fake LLM provider and fake runtime only.
"""

import pytest
from sqlalchemy import select

from src.boom.engine import TaskCancelled
from src.boom.engine import service as engine
from src.boom.engine.models import Task, WorkflowEvent, WorkflowRun
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.models.audit_log import AuditLog
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.usage.models import UsageLedgerEntry
from src.project_intel.models import SnapshotFile
from src.quality.models import QualityRun
from src.recovery.models import RecoveryApproval, RecoveryCase, RecoveryProposal, RecoveryReport
from src.sandbox.fake_backend import STATE
from src.sandbox.models import SandboxJob, SandboxWorkspace, SandboxWorkspaceFile
from src.sandbox.workspace import files_of
from tests.agents.conftest import call, final
from tests.workflow_support import Clock

from .conftest import (
    LINT_REPO,
    approve_current,
    auth,
    base,
    drive_all,
    emulate_pytest,
    findings,
    get_case,
    junit,
    lint_from_files,
    make_snapshot,
    open_case,
    quality_run,
    registry,
    start_and_finish,
)


@pytest.fixture()
def lint_case(client, emulator, db, project, user):
    emulator.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    assert q["gate_outcome"] == "FAIL"
    target = findings(client, project, user, q["id"], check_id="lint")
    assert [f["rule"] for f in target] == ["ruff.F401"]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [target[0]["id"]]})
    return {"case": case, "quality": q, "snapshot": snap, "finding": target[0]}


# ── end to end ───────────────────────────────────────────────────────────────


def test_deterministic_repair_is_applied_in_the_sandbox_and_verified(client, lint_case, db, project, user):
    case, snap = lint_case["case"], lint_case["snapshot"]
    assert case["state"] == "PROPOSAL_READY", case
    assert case["classification"]["category"] == "LINT_ERROR" and case["classification"]["verified"]
    d = client.get(f"{base(project)}/cases/{case['id']}/diagnosis", headers=auth(user.id)).json()["diagnosis"]
    assert d["probable_root_cause"]["basis"] == "tool_result" and d["hypotheses"] == []
    assert d["observations"][0]["evidence"]["finding_id"] == lint_case["finding"]["id"]
    p = client.get(
        f"{base(project)}/cases/{case['id']}/proposals/{case['current_proposal_id']}", headers=auth(user.id)
    ).json()
    assert p["generated_by"] == "deterministic:ruff.F401" and p["risk"] == "LOW" and p["hash_valid"]
    assert [f["path"] for f in p["files"]] == ["app/core.py"]
    assert p["patch"]["files"][0]["hunks"] == [{"start_line": 1, "old_lines": ["import os"], "new_lines": []}]
    assert "-import os" in p["diffs"]["app/core.py"]
    r = approve_current(client, project, user, case)
    assert r.status_code == 200 and r.json()["state"] == "APPROVED", r.text
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["state"] == "VERIFIED" and final_case["outcome"] == "VERIFIED", final_case
    v = client.get(f"{base(project)}/cases/{case['id']}/verification", headers=auth(user.id)).json()
    assert v["targets"] == [{"finding_id": lint_case["finding"]["id"], "result": "resolved"}]
    assert v["repaired_revision_sha256"] == p["expected_revision_sha256"] != case["base_revision_sha256"]
    # The repair ran as a sandbox job approved through the proposal; the verification as a delegated quality run.
    jobs = (
        db.execute(
            select(SandboxJob).where(SandboxJob.project_id == project.id, SandboxJob.approval_source.like("recovery:%"))
        )
        .scalars()
        .all()
    )
    assert len(jobs) == 1 and jobs[0].spec["network"]["mode"] == "none" and jobs[0].cleanup_status == "done"
    q2 = db.get(QualityRun, v["verification_quality_run_id"])
    assert q2.approval_source.startswith("recovery:") and q2.revision_sha256 == v["repaired_revision_sha256"]
    assert q2.gate_outcome == "PASS" and q2.approved_by == user.id
    # Original snapshot untouched; the base workspace still at the original revision; the repair is a new revision.
    db.expire_all()
    rows = {
        f.path: f.sha256 for f in db.execute(select(SnapshotFile).where(SnapshotFile.snapshot_id == snap.id)).scalars()
    }
    base_ws = db.get(SandboxWorkspace, final_case["base_workspace_id"])
    assert base_ws.revision_sha256 == case["base_revision_sha256"]
    assert {f.path: f.sha256 for f in files_of(db, base_ws)} == {p_: s for p_, s in rows.items() if s}
    files = client.get(f"{base(project)}/cases/{case['id']}/files", headers=auth(user.id)).json()
    assert files["applied"] and files["files"][0]["diff"]
    rep = client.get(f"{base(project)}/cases/{case['id']}/report?kind=repair", headers=auth(user.id)).json()
    assert rep["summary"]["outcome"] == "VERIFIED" and rep["diagnosis"]["ai_hypotheses"] == []
    assert rep["reproduction"]["repaired_revision_sha256"] == v["repaired_revision_sha256"]
    md = client.get(f"{base(project)}/cases/{case['id']}/report?format=markdown&kind=repair", headers=auth(user.id))
    assert "Verified observations" in md.text and "AI-generated hypotheses" in md.text
    states = [
        e["to_state"]
        for e in client.get(f"{base(project)}/cases/{case['id']}/events", headers=auth(user.id)).json()["state_history"]
    ]
    assert states == [
        "CREATED",
        "ANALYZING",
        "DIAGNOSED",
        "PROPOSAL_READY",
        "AWAITING_APPROVAL",
        "APPROVED",
        "APPLYING",
        "APPLIED",
        "VERIFYING",
        "VERIFIED",
    ]
    assert db.query(AuditLog).filter(AuditLog.action.like("recovery.case.%")).count() >= 9


def test_manual_rollback_restores_the_base_revision_and_preserves_history(
    client, lint_case, db, project, user, other_user
):
    case = lint_case["case"]
    approve_current(client, project, user, case)
    start_and_finish(client, project, user, case["id"])
    organizations_repo.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    url = f"{base(project)}/cases/{case['id']}/rollback"
    assert client.post(url, headers=auth(other_user.id), json={"reason": "member tries it"}).status_code == 403
    r = client.post(url, headers=auth(user.id), json={"reason": "product decided to keep the import"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "ROLLED_BACK" and r.json()["rollback"]["verified"]
    db.expire_all()
    attempt_ws = db.get(
        SandboxWorkspace,
        r.json()["attempts"][0]
        and db.execute(
            select(SandboxJob.workspace_id).where(SandboxJob.approval_source.like("recovery:%"))
        ).scalar_one(),
    )
    assert attempt_ws.revision_sha256 == case["base_revision_sha256"]
    assert client.post(url, headers=auth(user.id), json={"reason": "again, please"}).status_code == 409
    # History preserved: proposals, approvals, reports and the verified attempt remain.
    assert db.query(RecoveryProposal).filter_by(case_id=case["id"]).count() == 1
    assert db.query(RecoveryApproval).filter_by(case_id=case["id"]).count() == 1
    assert {r.kind for r in db.query(RecoveryReport).filter_by(case_id=case["id"])} >= {
        "analysis",
        "repair",
        "rollback",
    }
    hist = client.get(f"{base(project)}/history", headers=auth(user.id)).json()["items"][0]
    assert hist["attempts"][0]["outcome"] == "VERIFIED" and hist["history"][-1]["to_state"] == "ROLLED_BACK"


def test_regression_fails_verification_and_policy_rollback_restores(client, emulator, db, project, user):
    r = client.put(
        f"{base(project)}/policies",
        headers=auth(user.id),
        json={"document": {"rollback": "automatic_on_failed_verification"}},
    )
    assert r.status_code == 201
    emulator.scripts["lint.ruff"] = lint_from_files()

    # The "repair" removes `import os` but this emulated test suite depends on it: a new failing test appears.
    def pytest_needs_os(params, inputs):
        failing = "import os" not in inputs["app/core.py"].decode()
        return (
            {"status": "ran", "tool": {"name": "pytest"}, "exit_code": 1 if failing else 0, "junit": "junit.xml"},
            {"quality/junit.xml": junit([("tests.test_core", "test_add", "failed" if failing else "passed")])},
        )

    emulator.scripts["tests.pytest"] = pytest_needs_os
    test_src = "import pytest\n\nfrom app.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    repo = {**LINT_REPO, "tests/test_core.py": test_src}
    snap = make_snapshot(db, project, repo)
    q = quality_run(client, project, user, snap.id, profile="standard")
    target = findings(client, project, user, q["id"], check_id="lint")[0]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [target["id"]]})
    approve_current(client, project, user, case)
    final_case = start_and_finish(client, project, user, case["id"])
    v = client.get(f"{base(project)}/cases/{case['id']}/verification", headers=auth(user.id)).json()
    cmp = client.get(f"{base(project)}/cases/{case['id']}/comparison", headers=auth(user.id)).json()
    assert v["outcome"] == "FAILED_VERIFICATION", v
    assert any(n["check_id"] == "tests" for n in cmp["new"]) or cmp["check_regressions"]
    assert final_case["state"] == "ROLLED_BACK", final_case  # policy-authorized automatic rollback
    assert final_case["current_revision_sha256"] == final_case["base_revision_sha256"]


def test_a_repair_that_leaves_the_defect_fails_verification(client, emulator, db, project, user):
    emulator.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="lint")[0]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [t["id"]]})
    assert case["state"] == "PROPOSAL_READY"
    # From now on the tool keeps reporting the defect at the edited location: the repair did not fix it.
    emulator.scripts["lint.ruff"] = lambda params, inputs: {
        "status": "ran",
        "tool": {"name": "ruff"},
        "mode": "lint",
        "exit_code": 1,
        "cwd": "/workspace/work",
        "report": [
            {
                "code": "F401",
                "message": "`os` imported but unused",
                "filename": "/workspace/work/app/core.py",
                "location": {"row": 1, "column": 8},
            }
        ],
    }
    approve_current(client, project, user, case)
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["outcome"] == "FAILED_VERIFICATION" and final_case["state"] == "FAILED", final_case


def test_missing_evidence_never_yields_verified(client, lint_case, emulator, project, user):
    emulator.scripts["lint.ruff"] = {"status": "tool_unavailable", "tool": {"name": "ruff"}}
    case = lint_case["case"]
    approve_current(client, project, user, case)
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["outcome"] == "INCOMPLETE_VERIFICATION" and final_case["state"] == "NEEDS_HUMAN_REVIEW"
    cmp = client.get(f"{base(project)}/cases/{case['id']}/comparison", headers=auth(user.id)).json()
    assert cmp["targets"][0]["result"] == "not_reverified"


def test_targets_resolved_but_gate_failing_is_only_partial(client, emulator, db, project, user):
    emulator.scripts["lint.ruff"] = lint_from_files()
    emulator.scripts["format.ruff"] = {
        "status": "ran",
        "tool": {"name": "ruff"},
        "mode": "format",
        "exit_code": 1,
        "output_tail": "Would reformat: README.md",
    }
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="lint")[0]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [t["id"]]})
    approve_current(client, project, user, case)
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["outcome"] == "PARTIALLY_VERIFIED" and final_case["state"] == "NEEDS_HUMAN_REVIEW"


# ── agent-driven diagnosis and repair ────────────────────────────────────────

CALC_REPO = {
    "app/__init__.py": "",
    "app/calc.py": "def add(a, b):\n    return a - b\n",
    "tests/test_calc.py": "import pytest\n\nfrom app.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
}


def _calc_case(client, wired, emulator, db, project, user, plan_edits, *, hypotheses=None, planner_reads="app/calc.py"):
    emulator.scripts["tests.pytest"] = emulate_pytest("app/calc.py", "return a - b")
    snap = make_snapshot(db, project, CALC_REPO)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="tests")
    assert t and t[0]["rule"] == "tests.failure"
    wired["llm"].scripts["root_cause_analyst"] = [
        call("recovery.get_case"),
        call("recovery.read_file", path="app/calc.py"),
        final(
            summary="add subtracts",
            hypotheses=hypotheses
            or [{"statement": "add() subtracts instead of adding", "confidence": "high", "evidence": ["app/calc.py"]}],
        ),
    ]
    wired["llm"].scripts["repair_planner"] = [
        call("recovery.get_case"),
        call("recovery.read_file", path=planner_reads),
        final(
            summary="use addition", edits=plan_edits, expected_outcome="test_add passes", side_effects=["none expected"]
        ),
    ]
    return open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [t[0]["id"]]})


FIX = [
    {
        "path": "app/calc.py",
        "op": "modify",
        "reason": "add must add",
        "hunks": [{"start_line": 2, "old_lines": ["    return a - b"], "new_lines": ["    return a + b"]}],
    }
]


def test_agent_hypothesis_and_plan_are_validated_approved_applied_and_verified(
    client, wired, emulator, db, project, user
):
    case = _calc_case(client, wired, emulator, db, project, user, FIX)
    assert case["state"] == "PROPOSAL_READY", case
    d = case["diagnosis"]
    assert d["probable_root_cause"]["basis"] == "hypothesis" and d["hypotheses"][0]["basis"] == "hypothesis"
    assert d["observations"] and all(o["basis"] != "hypothesis" for o in d["observations"])
    p = client.get(
        f"{base(project)}/cases/{case['id']}/proposals/{case['current_proposal_id']}", headers=auth(user.id)
    ).json()
    assert p["generated_by"].startswith("agent:") and p["risk"] == "MEDIUM" and p["explanation"]["ai_generated"]
    approve_current(client, project, user, case)
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["state"] == "VERIFIED", final_case
    runs = [r for (r,) in db.execute(select(WorkflowRun.id).where(WorkflowRun.workflow_type == "agent_execution"))]
    assert len(runs) == 2 and db.query(UsageLedgerEntry).filter(UsageLedgerEntry.run_id.in_(runs)).count() == 6


def test_stale_or_unexpected_agent_edits_are_rejected(client, wired, emulator, db, project, user):
    stale = [
        {**FIX[0], "hunks": [{"start_line": 2, "old_lines": ["    return a * b"], "new_lines": ["    return a + b"]}]}
    ]
    case = _calc_case(client, wired, emulator, db, project, user, stale)
    assert case["state"] == "NEEDS_HUMAN_REVIEW" and case["failure_code"] == "INVALID_PROPOSAL_STALE_BASE"


def test_out_of_scope_edits_are_rejected(client, wired, emulator, db, project, user):
    other = [{"path": "README.md", "op": "create", "content": "x\n", "reason": "unrelated"}]
    case = _calc_case(client, wired, emulator, db, project, user, other)
    assert case["failure_code"] == "INVALID_PROPOSAL_UNEXPECTED_FILE"


def test_prohibited_repairs_are_rejected_and_never_approvable(client, wired, emulator, db, project, user):
    weaken = [
        {
            "path": "tests/test_calc.py",
            "op": "modify",
            "reason": "make it pass",
            "hunks": [{"start_line": 7, "old_lines": ["    assert add(1, 2) == 3"], "new_lines": ["    pass"]}],
        }
    ]
    case = _calc_case(client, wired, emulator, db, project, user, weaken, planner_reads="tests/test_calc.py")
    assert case["state"] == "REJECTED" and case["failure_code"] == "PROHIBITED_REPAIR", case
    p = db.get(RecoveryProposal, case["current_proposal_id"])
    assert p.status == "prohibited" and p.risk == "PROHIBITED"
    assert any("removes test assertions" in r for r in p.risk_reasons)
    r = client.post(
        f"{base(project)}/cases/{case['id']}/proposals/{p.id}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "proposal_sha256": p.proposal_sha256},
    )
    assert r.status_code == 409
    assert not db.query(SandboxJob).filter(SandboxJob.approval_source.like("recovery:%")).count()


def test_llm_budget_zero_routes_to_human_review_without_any_provider_call(client, wired, emulator, db, project, user):
    client.put(f"{base(project)}/policies", headers=auth(user.id), json={"document": {"max_llm_tokens_per_case": 0}})
    case = _calc_case(client, wired, emulator, db, project, user, FIX)
    assert case["state"] == "NEEDS_HUMAN_REVIEW", case
    assert db.query(WorkflowRun).filter_by(workflow_type="agent_execution").count() == 0
    assert db.query(UsageLedgerEntry).count() == 0


# ── approvals ────────────────────────────────────────────────────────────────


def test_approval_is_exact_admin_only_and_invalidated_by_a_new_proposal(
    client, lint_case, db, project, user, other_user
):
    case = lint_case["case"]
    pid = case["current_proposal_id"]
    root = f"{base(project)}/cases/{case['id']}/proposals/{pid}"
    assert (
        client.post(
            f"{root}/approval", headers=auth(user.id), json={"decision": "approved", "proposal_sha256": "0" * 64}
        ).status_code
        == 409
    )  # not awaiting yet
    client.post(f"{root}/request-approval", headers=auth(user.id))
    assert (
        client.post(
            f"{root}/approval", headers=auth(user.id), json={"decision": "approved", "proposal_sha256": "0" * 64}
        ).json()["code"]
        == "proposal_mismatch"
    )
    organizations_repo.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    p = db.get(RecoveryProposal, pid)
    assert (
        client.post(
            f"{root}/approval",
            headers=auth(other_user.id),
            json={"decision": "approved", "proposal_sha256": p.proposal_sha256},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{root}/approval",
            headers=auth(user.id),
            json={"decision": "approved", "proposal_sha256": p.proposal_sha256},
        ).status_code
        == 200
    )
    r = client.post(f"{base(project)}/cases/{case['id']}/proposals", headers=auth(user.id))
    assert r.status_code == 202
    db.expire_all()
    assert db.query(RecoveryApproval).filter(RecoveryApproval.invalidated_at.is_not(None)).count() == 1
    assert client.post(f"{base(project)}/cases/{case['id']}/start", headers=auth(user.id)).status_code == 409
    drive_all(registry(), r.json()["run_id"])
    new_case = get_case(client, project, user, case["id"])
    assert new_case["state"] == "PROPOSAL_READY" and new_case["current_proposal_id"] != pid
    assert db.get(RecoveryProposal, pid).status == "superseded"


def test_high_risk_needs_explicit_acknowledgement(client, wired, emulator, db, project, user):
    repo = {
        "app/__init__.py": "",
        "app/auth.py": "def allowed(user):\n    return user is None\n",
        "tests/test_auth.py": "import pytest\n\nfrom app.auth import allowed\n\n\ndef test_allowed():\n"
        "    assert allowed('u')\n",
    }

    def pytest_auth(params, inputs):
        failing = "user is None" in inputs["app/auth.py"].decode()
        return (
            {"status": "ran", "tool": {"name": "pytest"}, "exit_code": 1 if failing else 0, "junit": "junit.xml"},
            {"quality/junit.xml": junit([("tests.test_auth", "test_allowed", "failed" if failing else "passed")])},
        )

    emulator.scripts["tests.pytest"] = pytest_auth
    snap = make_snapshot(db, project, repo)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="tests")[0]
    edits = [
        {
            "path": "app/auth.py",
            "op": "modify",
            "reason": "invert the check",
            "hunks": [
                {
                    "start_line": 2,
                    "old_lines": ["    return user is None"],
                    "new_lines": ["    return user is not None"],
                }
            ],
        }
    ]
    wired["llm"].scripts["root_cause_analyst"] = [
        call("recovery.read_file", path="app/auth.py"),
        final(
            summary="inverted",
            hypotheses=[
                {"statement": "allowed() inverts its condition", "confidence": "medium", "evidence": ["app/auth.py"]}
            ],
        ),
    ]
    wired["llm"].scripts["repair_planner"] = [
        call("recovery.read_file", path="app/auth.py"),
        final(summary="fix", edits=edits, expected_outcome="passes"),
    ]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [t["id"]]})
    assert case["state"] == "PROPOSAL_READY", case
    p = db.get(RecoveryProposal, case["current_proposal_id"])
    assert p.risk == "HIGH" and any("sensitive path" in r for r in p.risk_reasons)
    r = approve_current(client, project, user, case)
    assert r.status_code == 422 and r.json()["code"] == "high_risk_acknowledgement_required"
    ok = approve_current(client, project, user, get_case(client, project, user, case["id"]), acknowledge_high_risk=True)
    assert ok.status_code == 200 and ok.json()["approval"]["acknowledged_high_risk"] is True
    assert start_and_finish(client, project, user, case["id"])["state"] == "VERIFIED"


def test_a_tampered_proposal_is_never_applied(client, lint_case, db, project, user):
    case = lint_case["case"]
    approve_current(client, project, user, case)
    p = db.get(RecoveryProposal, case["current_proposal_id"])
    patch = dict(p.patch)
    patch["files"] = [
        {
            **patch["files"][0],
            "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": ["import os, subprocess"]}],
        }
    ]
    p.patch = patch
    db.commit()
    final_case = start_and_finish(client, project, user, case["id"])
    assert final_case["state"] == "FAILED" and final_case["failure_code"] == "PROPOSAL_TAMPERED"
    assert not STATE.runs or all(
        not j.approval_source or not j.approval_source.startswith("recovery:") for j in db.query(SandboxJob).all()
    )


def test_a_changed_baseline_blocks_approval(client, lint_case, db, project, user):
    case = lint_case["case"]
    row = db.execute(
        select(SandboxWorkspaceFile).where(
            SandboxWorkspaceFile.workspace_id == case["base_workspace_id"], SandboxWorkspaceFile.path == "app/core.py"
        )
    ).scalar_one()
    ws = db.get(SandboxWorkspace, case["base_workspace_id"])
    from src.sandbox import workspace as workspaces

    workspaces.write_file(db, ws, row.path, b"import os\n# edited\n")
    db.commit()
    r = approve_current(client, project, user, case)
    assert r.status_code == 409 and r.json()["code"] == "stale_proposal"


# ── classification boundaries ────────────────────────────────────────────────


def test_environment_failures_are_not_answered_with_a_patch(client, emulator, db, project, user):
    emulator.scripts["typecheck.mypy"] = {"status": "tool_unavailable", "tool": {"name": "mypy"}}
    snap = make_snapshot(db, project, {k: v for k, v in LINT_REPO.items()})
    q = quality_run(client, project, user, snap.id, profile="standard")
    case = open_case(client, project, user, {"quality_run_id": q["id"], "check_ids": ["typecheck"]})
    assert case["classification"]["category"] == "ENVIRONMENT_FAILURE"
    assert case["state"] == "NEEDS_HUMAN_REVIEW" and case["diagnosis"]["recommended_action"] == "fix_environment"
    assert case["current_proposal_id"] is None


def test_secret_exposure_goes_to_human_review(client, emulator, db, project, user):
    snap = make_snapshot(db, project, {**LINT_REPO, "app/keys.py": "KEY = 'AKIAABCDEFGHIJKLMNOP'\n"})
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="secrets")[0]
    case = open_case(client, project, user, {"quality_run_id": q["id"], "finding_ids": [t["id"]]})
    assert case["classification"]["category"] == "SECRET_EXPOSURE" and case["state"] == "NEEDS_HUMAN_REVIEW"
    assert case["diagnosis"]["recommended_action"] == "revoke_and_rotate_secret"
    assert "AKIAABCDEFGHIJKLMNOP" not in str(
        client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    )


def test_manual_case_without_evidence_needs_human_review(client, emulator, db, project, user):
    snap = make_snapshot(db, project, LINT_REPO)
    case = open_case(
        client, project, user, {"snapshot_id": snap.id, "description": "Something is slow somewhere."}, manual=True
    )
    assert case["origin"] == "manual" and case["state"] == "NEEDS_HUMAN_REVIEW"
    assert case["classification"]["verified"] is False


# ── cancellation, recovery, fencing ──────────────────────────────────────────


def test_cancellation_stops_pending_work(client, wired, emulator, db, project, user):
    emulator.scripts["tests.pytest"] = emulate_pytest("app/calc.py", "return a - b")
    snap = make_snapshot(db, project, CALC_REPO)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="tests")[0]
    r = client.post(
        f"{base(project)}/cases/from-quality",
        headers=auth(user.id),
        json={"quality_run_id": q["id"], "finding_ids": [t["id"]]},
    )
    case = r.json()
    from src.boom.engine.worker import TaskWorker

    w = TaskWorker(registry(), get_session_factory(), worker_id="w", lease_seconds=300)
    for _ in range(4):  # init, context, classify, diagnose (spawns the agent child and suspends)
        w.run_once()
    c = client.post(f"{base(project)}/cases/{case['id']}/cancel", headers=auth(user.id))
    assert c.status_code == 200 and c.json()["state"] == "CANCELLED"
    drive_all(registry(), case["analysis_run_id"])
    db.expire_all()
    assert all(
        r.status in ("cancelled", "completed", "failed")
        for r in db.query(WorkflowRun).filter_by(workflow_type="agent_execution")
    )
    assert get_case(client, project, user, case["id"])["state"] == "CANCELLED"
    assert client.post(f"{base(project)}/cases/{case['id']}/cancel", headers=auth(user.id)).status_code == 409


def test_a_missed_wakeup_is_recovered_by_reconcile(client, lint_case, db, project, user, monkeypatch):
    from src.workflows import recovery as rw

    case = lint_case["case"]
    approve_current(client, project, user, case)
    monkeypatch.setattr(rw, "wake", lambda *a, **k: False)
    r = client.post(f"{base(project)}/cases/{case['id']}/start", headers=auth(user.id))
    run_id = r.json()["attempt"]["run_id"]
    drive_all(registry(), run_id, max_cycles=200)
    assert db.get(WorkflowRun, run_id).status == "waiting_approval"  # parked although its sandbox job finished
    monkeypatch.undo()
    rec = client.post(f"{base(project)}/reconcile", headers=auth(user.id)).json()
    assert rec["woken"]
    drive_all(registry(), run_id)
    assert get_case(client, project, user, case["id"])["state"] == "VERIFIED"


def test_a_stale_worker_cannot_move_the_case(client, emulator, db, project, user):
    emulator.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    t = findings(client, project, user, q["id"], check_id="lint")[0]
    case = client.post(
        f"{base(project)}/cases/from-quality",
        headers=auth(user.id),
        json={"quality_run_id": q["id"], "finding_ids": [t["id"]]},
    ).json()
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
        registry().get_handler("recovery.init", 1).run(ctx)
    s1.close()
    db.expire_all()
    assert db.get(RecoveryCase, case["id"]).state == "CREATED"


# ── tenancy ──────────────────────────────────────────────────────────────────


def test_tenant_isolation(client, lint_case, db, project, user, other_user):
    case = lint_case["case"]
    stranger = auth(other_user.id)
    for path in ("", "/diagnosis", "/proposals", "/events", "/files", "/report"):
        assert client.get(f"{base(project)}/cases/{case['id']}{path}", headers=stranger).status_code == 403, path
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    other = f"/v1/projects/{project_b.id}/recovery"
    for path in ("", "/diagnosis", "/proposals", "/events"):
        assert client.get(f"{other}/cases/{case['id']}{path}", headers=stranger).status_code == 404, path
    pid = case["current_proposal_id"]
    assert (
        client.post(
            f"{other}/cases/{case['id']}/proposals/{pid}/approval",
            headers=stranger,
            json={"decision": "approved", "proposal_sha256": "a" * 64},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{other}/cases/from-quality",
            headers=stranger,
            json={"quality_run_id": lint_case["quality"]["id"], "finding_ids": [lint_case["finding"]["id"]]},
        ).status_code
        == 404
    )
    assert client.get(f"{other}/history", headers=stranger).json()["items"] == []
    # Policies are per project.
    client.put(f"{other}/policies", headers=stranger, json={"document": {"max_repair_attempts": 1}})
    assert client.get(f"{base(project)}/policies", headers=auth(user.id)).json()["versions"] == []


def test_agents_cannot_read_another_projects_case(client, wired, lint_case, db, project, user, other_user):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    wired["llm"].scripts["root_cause_analyst"] = [call("recovery.get_case"), final(summary="nothing")]
    r = client.post(
        f"/v1/projects/{project_b.id}/agent-executions",
        headers=auth(other_user.id),
        json={"agent_id": "root_cause_analyst", "input": {"case_id": lint_case["case"]["id"]}},
    )
    from tests.workflow_support import run_until_settled

    run_until_settled(registry(), r.json()["run_id"])
    result = client.get(
        f"/v1/projects/{project_b.id}/agent-executions/{r.json()['execution_id']}", headers=auth(other_user.id)
    ).json()
    assert result["actions"][0]["error_code"] == "CASE_NOT_FOUND"


def test_recovery_tools_are_read_only():
    from src.workflows.agents import build_agent_registry

    tools = build_agent_registry().tools
    rec = [t for t in tools.all() if t.tool_id.startswith("recovery.")]
    assert {t.ref for t in rec} == {"recovery.get_case@1", "recovery.read_file@1"}
    assert all(not t.mutating and not t.requires_approval and not t.external_side_effects for t in rec)


def test_events_are_ordered_per_run(client, lint_case, db, project, user):
    case = lint_case["case"]
    seqs = [
        e.seq
        for e in db.execute(
            select(WorkflowEvent).where(WorkflowEvent.run_id == case["analysis_run_id"]).order_by(WorkflowEvent.seq)
        ).scalars()
    ]
    assert seqs == list(range(1, len(seqs) + 1))
    types = [e.event_type for e in db.query(WorkflowEvent).filter_by(run_id=case["analysis_run_id"])]
    assert "RECOVERY_CLASSIFIED" in types and "RECOVERY_STATE_CHANGED" in types
    assert db.query(Task).filter_by(run_id=case["analysis_run_id"], status="succeeded").count() == 7


def test_concurrent_state_changes_are_compare_and_set(client, lint_case, db, project, user):
    from src.recovery.contracts import IllegalTransition
    from src.workflows import recovery as rw

    case = lint_case["case"]
    s1, s2 = get_session_factory()(), get_session_factory()()
    try:
        rw.transition(
            s1, case["id"], "AWAITING_APPROVAL", actor=f"user:{user.id}", reason="first", expected="PROPOSAL_READY"
        )
        s1.commit()
        with pytest.raises(rw.StaleState):  # the second writer read PROPOSAL_READY before the first commit
            rw.transition(
                s2, case["id"], "AWAITING_APPROVAL", actor=f"user:{user.id}", reason="second", expected="PROPOSAL_READY"
            )
        s2.rollback()
        with pytest.raises(IllegalTransition):
            rw.transition(s2, case["id"], "APPLYING", actor=f"user:{user.id}", reason="skip approval")
        s2.rollback()
        with pytest.raises(Exception, match="VERIFICATION_REQUIRED|not allowed"):
            rw.transition(s2, case["id"], "VERIFIED", actor=f"user:{user.id}", reason="claim success")
    finally:
        s1.close()
        s2.close()
    hist = client.get(f"{base(project)}/cases/{case['id']}/events", headers=auth(user.id)).json()["state_history"]
    assert [h["to_state"] for h in hist].count("AWAITING_APPROVAL") == 1


def test_starting_twice_is_idempotent_and_retries_do_not_duplicate(client, lint_case, db, project, user):
    case = lint_case["case"]
    approve_current(client, project, user, case)
    a = client.post(f"{base(project)}/cases/{case['id']}/start", headers=auth(user.id))
    b = client.post(f"{base(project)}/cases/{case['id']}/start", headers=auth(user.id))
    assert a.status_code == 202 and b.status_code in (200, 202)
    assert a.json()["attempt"]["id"] == b.json()["attempt"]["id"]
    drive_all(registry(), a.json()["attempt"]["run_id"])
    assert get_case(client, project, user, case["id"])["state"] == "VERIFIED"
    assert db.query(SandboxJob).filter(SandboxJob.approval_source.like("recovery:%")).count() == 1
    assert db.query(QualityRun).filter(QualityRun.approval_source.like("recovery:%")).count() == 1
