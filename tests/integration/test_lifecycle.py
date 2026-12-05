"""
The canonical BuildSphere lifecycle, end to end, through the real API, real workers and real database (Phase 11).

idea -> Engineering Brief (clarifications, exact-hash approval) -> engineering plan -> repository import and
analysis (X-Ray) -> Quality Guardian on the imported revision (plan approval) -> gate FAIL -> Recovery case ->
evidence-based diagnosis -> exact-hash repair approval -> sandboxed application -> independent verification ->
Delivery change set (exact-hash approval) -> commit + push (fake provider) -> release built in the sandbox ->
release approval -> production deployment plan (exact-hash approval) -> fake deployment -> health -> report.

Every hand-off is asserted: the output of one system is the input of the next, approvals bind to the exact hash
of what they authorize, hashes are re-checked downstream, and the final report links every identifier. Fake
providers are asserted to be labelled as not live.
"""

import uuid

from src.delivery.fakes import FakeRepositoryProvider
from tests.agents.conftest import call, final
from tests.intelligence.fixtures import IDEA
from tests.project_intel.fixtures import make_zip
from tests.recovery.conftest import LINT_REPO, lint_from_files

from .conftest import auth, ok


def test_canonical_lifecycle(client, system, project, user, db):
    h, p = auth(user.id), f"/v1/projects/{project.id}"
    system.emulator.scripts["lint.ruff"] = lint_from_files()  # ruff evidence derived from the actual input files

    # ── 1-6 BuildSphere Intelligence: idea -> brief -> clarifications -> exact-hash approval ────────────────────
    ok(client.put(f"{p}/intelligence/idea", json=IDEA, headers=h), 201)
    run1 = ok(client.post(f"{p}/intelligence/brief-runs", headers=h), 202)
    system.drive(run1["id"])
    run1 = ok(client.get(f"{p}/intelligence/brief-runs/{run1['id']}", headers=h))
    assert run1["approval"] == "not_ready"  # blocking questions are open: nothing is offered for approval
    questions = ok(client.get(f"{p}/intelligence/clarifications?status=open", headers=h))
    assert questions
    ok(
        client.post(
            f"{p}/intelligence/clarifications/answers",
            headers=h,
            json={"answers": [{"question_id": q["id"], "answer": f"Answer {q['id']}"} for q in questions]},
        )
    )
    run2 = ok(client.post(f"{p}/intelligence/brief-runs", headers=h), 202)
    system.drive(run2["id"])
    run2 = ok(client.get(f"{p}/intelligence/brief-runs/{run2['id']}", headers=h))
    assert run2["status"] == "waiting_approval" and run2["approval"] == "waiting"
    snapshot = run2["snapshot"]
    for kind in ("requirements", "srs", "feasibility", "technology", "architecture"):
        art = ok(client.get(f"{p}/intelligence/artifacts/{kind}", headers=h))
        assert art["provider"] == "fake" and len(art["content_sha256"]) == 64
    approve = f"{p}/intelligence/brief-runs/{run2['id']}/approval"
    assert client.post(approve, json={"decision": "approved", "content_sha256": "0" * 64}, headers=h).status_code == 409
    approved = ok(
        client.post(approve, json={"decision": "approved", "content_sha256": snapshot["content_sha256"]}, headers=h)
    )
    assert approved["approval"] == "approved"

    # ── 7 Engineering plan: only from the approved snapshot, bound to its hash ──────────────────────────────────
    plan_run = ok(client.post(f"{p}/planning-runs", json={"snapshot_version": snapshot["version"]}, headers=h), 202)
    assert plan_run["spec_snapshot_sha256"] == snapshot["content_sha256"] and plan_run["managed_by"] is None
    assert system.drive(plan_run["id"]) == "completed"
    plan_detail = ok(client.get(f"{p}/runs/{plan_run['id']}", headers=h))
    plan_task = ok(client.get(f"{p}/runs/{plan_run['id']}/tasks/{plan_detail['tasks'][0]['id']}", headers=h))
    plan_artifact = ok(
        client.get(f"/v1/projects/{project.id}/artifacts/{plan_task['result']['artifact_id']}", headers=h)
    )
    assert plan_artifact["artifact_type"] == "engineering_plan"
    assert plan_artifact["metadata"]["plan_sha256"] == plan_task["result"]["plan_sha256"]

    # ── 8-9 Project Intelligence: archive import -> snapshot -> analysis -> X-Ray ───────────────────────────────
    imp = ok(
        client.post(
            f"{p}/repository/imports/archive",
            content=make_zip(LINT_REPO),
            headers=auth(user.id, **{"Content-Type": "application/zip"}),
        ),
        202,
    )
    assert system.drive(imp["id"]) == "completed"
    imp = ok(client.get(f"{p}/repository/imports/{imp['id']}", headers=h))
    snapshot_id, analysis_id = imp["snapshot_id"], imp["analysis_id"]
    graph = ok(client.get(f"{p}/repository/analyses/{analysis_id}/graph", headers=h))
    assert graph["statistics"]["nodes"] > 0 and any(n["path"] == "app/core.py" for n in graph["nodes"])
    ok(client.get(f"{p}/repository/analyses/{analysis_id}/reports/architecture", headers=h))

    # ── 13-16 Quality Guardian on exactly the imported revision; plan approval binds the plan hash ──────────────
    q1 = ok(client.post(f"{p}/quality/runs", json={"snapshot_id": snapshot_id, "profile": "quick"}, headers=h), 202)
    system.drive(q1["run_id"])
    qplan = ok(client.get(f"{p}/quality/runs/{q1['id']}/plan", headers=h))
    decide = f"{p}/quality/runs/{q1['id']}/approval"
    assert client.post(decide, json={"decision": "approved", "plan_sha256": "f" * 64}, headers=h).status_code == 409
    ok(client.post(decide, json={"decision": "approved", "plan_sha256": qplan["plan_sha256"]}, headers=h))
    system.drive(q1["run_id"])
    q1 = ok(client.get(f"{p}/quality/runs/{q1['id']}", headers=h))
    assert q1["status"] == "completed" and q1["gate_outcome"] == "FAIL" and q1["input"]["snapshot_id"] == snapshot_id
    finding = next(f for f in ok(client.get(f"{p}/quality/runs/{q1['id']}/findings?check_id=lint", headers=h))["items"])
    assert finding["rule"] == "ruff.F401" and finding["revision_sha256"] == q1["revision_sha256"]

    # ── 17-22 Recovery: diagnosis from evidence -> exact-hash approval -> sandbox apply -> verification ──────────
    rc = ok(
        client.post(
            f"{p}/recovery/cases/from-quality",
            json={"quality_run_id": q1["id"], "finding_ids": [finding["id"]]},
            headers=h,
        ),
        202,
    )
    system.drive(rc["analysis_run_id"])
    rc = ok(client.get(f"{p}/recovery/cases/{rc['id']}", headers=h))
    assert rc["state"] == "PROPOSAL_READY" and rc["base_revision_sha256"] == q1["revision_sha256"]
    assert rc["diagnosis"]["observations"][0]["evidence"]["finding_id"] == finding["id"]
    proposal = ok(client.get(f"{p}/recovery/cases/{rc['id']}/proposals/{rc['current_proposal_id']}", headers=h))
    assert proposal["hash_valid"] and proposal["base_revision_sha256"] == q1["revision_sha256"]
    rbase = f"{p}/recovery/cases/{rc['id']}/proposals/{proposal['id']}"
    ok(client.post(f"{rbase}/request-approval", headers=h))
    assert (
        client.post(
            f"{rbase}/approval", json={"decision": "approved", "proposal_sha256": "a" * 64}, headers=h
        ).status_code
        == 409
    )
    ok(
        client.post(
            f"{rbase}/approval",
            json={"decision": "approved", "proposal_sha256": proposal["proposal_sha256"]},
            headers=h,
        )
    )
    attempt = ok(client.post(f"{p}/recovery/cases/{rc['id']}/start", headers=h), 202)["attempt"]
    system.drive(attempt["run_id"])
    rc = ok(client.get(f"{p}/recovery/cases/{rc['id']}", headers=h))
    assert rc["state"] == "VERIFIED" and rc["outcome"] == "VERIFIED"
    verification = ok(client.get(f"{p}/recovery/cases/{rc['id']}/verification", headers=h))
    q2 = ok(client.get(f"{p}/quality/runs/{verification['verification_quality_run_id']}", headers=h))
    assert q2["gate_outcome"] == "PASS" and q2["revision_sha256"] == verification["repaired_revision_sha256"]
    assert q2["revision_sha256"] == proposal["expected_revision_sha256"] != q1["revision_sha256"]
    assert q2["approval_source"].startswith("recovery:")  # delegated from the human approval, exactly bound

    # ── 23-24 Delivery: change set from the verified revision -> exact-hash approval -> commit -> push ──────────
    owner, name = "acme", f"svc-{uuid.uuid4().hex[:8]}"
    repo = ok(
        client.post(
            f"{p}/delivery/repositories",
            headers=h,
            json={"provider": "fake", "owner": owner, "name": name, "seed_snapshot_id": snapshot_id},
        ),
        201,
    )
    ok(
        client.put(
            f"{p}/delivery/policies",
            headers=h,
            json={
                "document": {
                    "allowed_repositories": [repo["full_name"]],
                    "required_quality_profile": "quick",
                    "allowed_targets": ["prod-target"],
                    "allowed_environments": ["production"],
                }
            },
        ),
        201,
    )
    case = ok(
        client.post(
            f"{p}/delivery/cases",
            headers=h,
            json={"quality_run_id": q2["id"], "recovery_case_id": rc["id"], "repository_id": repo["id"]},
        ),
        202,
    )
    system.drive(case["validation_run_id"])
    case = ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))
    assert case["state"] == "AWAITING_APPROVAL" and case["revision_sha256"] == q2["revision_sha256"]
    changeset = ok(client.get(f"{p}/delivery/cases/{case['id']}/changeset", headers=h))
    assert changeset["verified"] and [f["path"] for f in changeset["files"]] == ["app/core.py"]
    cs_approve = f"{p}/delivery/cases/{case['id']}/approval"
    assert (
        client.post(cs_approve, json={"decision": "approved", "changeset_sha256": "b" * 64}, headers=h).status_code
        == 409
    )
    ok(
        client.post(
            cs_approve, json={"decision": "approved", "changeset_sha256": changeset["changeset_sha256"]}, headers=h
        )
    )
    system.drive(case["validation_run_id"])
    case = ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))
    assert case["state"] == "PUSHED"
    fake = FakeRepositoryProvider()
    assert fake.branch(owner, name, case["branch"]).sha == case["commit_sha"]
    assert b"import os\n" not in fake.read_file(owner, name, case["commit_sha"], "app/core.py")
    assert fake.branch(owner, name, "main").sha == case["base_head_sha"]  # the default branch is untouched

    # ── 25-26 Release: sandbox build -> artifact re-verified against the revision -> exact-hash approval ────────
    release = ok(client.post(f"{p}/delivery/cases/{case['id']}/releases", json={}, headers=h), 202)
    system.drive(release["build_run_id"])
    release = ok(client.get(f"{p}/delivery/releases/{release['id']}", headers=h))
    assert release["state"] == "ready" and release["revision_sha256"] == q2["revision_sha256"]
    provenance = ok(client.get(f"{p}/delivery/releases/{release['id']}/provenance", headers=h))
    assert provenance["subject"]["sha256"] == release["artifact_sha256"]
    assert provenance["recovery"]["case_id"] == rc["id"] and provenance["quality"]["run_id"] == q2["id"]
    rel_approve = f"{p}/delivery/releases/{release['id']}/approval"
    assert client.post(rel_approve, json={"artifact_sha256": "c" * 64}, headers=h).status_code == 409
    ok(client.post(rel_approve, json={"artifact_sha256": release["artifact_sha256"]}, headers=h))

    # ── 27-29 Production deployment: plan -> explicit exact-hash approval -> fake provider -> health ────────────
    target = ok(client.post(f"{p}/delivery/targets", json={"name": "prod-target", "provider": "fake"}, headers=h), 201)
    env = ok(
        client.post(
            f"{p}/delivery/environments",
            headers=h,
            json={"name": "production", "kind": "production", "target_id": target["id"]},
        ),
        201,
    )
    dep = ok(
        client.post(
            f"{p}/delivery/cases/{case['id']}/deployments",
            headers=h,
            json={"release_id": release["id"], "environment_id": env["id"]},
        ),
        202,
    )
    system.drive(dep["run_id"])
    dep = ok(client.get(f"{p}/delivery/deployments/{dep['id']}", headers=h))
    assert dep["state"] == "awaiting_approval" and dep["artifact_sha256"] == release["artifact_sha256"]
    dep_approve = f"{p}/delivery/deployments/{dep['id']}/approval"
    assert (
        client.post(dep_approve, json={"decision": "approved", "plan_sha256": "d" * 64}, headers=h).status_code == 409
    )
    ok(client.post(dep_approve, json={"decision": "approved", "plan_sha256": dep["plan_sha256"]}, headers=h))
    system.drive(dep["run_id"])
    dep = ok(client.get(f"{p}/delivery/deployments/{dep['id']}", headers=h))
    assert dep["state"] == "succeeded" and dep["health"]["status"] == "PASS"

    # ── 11 Agent Runtime: the Release Analyst reviews the delivery (metered, advisory, cannot approve) ──────────
    system.llm.scripts["release_analyst"] = [
        call("delivery.get_case"),
        final(
            summary="Removes an unused import.",
            recommendation="ready_for_human_review",
            risks=[{"statement": "touches the core module", "severity": "low", "evidence": ["app/core.py"]}],
        ),
    ]
    ex = ok(
        client.post(
            f"{p}/agent-executions", headers=h, json={"agent_id": "release_analyst", "input": {"case_id": case["id"]}}
        ),
        202,
    )
    system.drive(ex["run_id"])
    ex = ok(client.get(f"{p}/agent-executions/{ex['execution_id']}", headers=h))
    assert ex["status"] == "succeeded" and ex["output"]["approves"] is False and ex["usage"]["requests"] == 2

    # ── 30 The report links the whole chain; fake integrations are labelled ─────────────────────────────────────
    report = ok(client.get(f"{p}/delivery/cases/{case['id']}/report", headers=h))
    chain = report["chain"]
    assert chain["quality"]["id"] == q2["id"] and chain["recovery"]["state"] == "VERIFIED"
    assert chain["recovery"]["verification_quality_run_id"] == q2["id"]
    assert chain["repository"]["commit_sha"] == case["commit_sha"]
    assert chain["releases"][0]["artifact_sha256"] == release["artifact_sha256"]
    assert [d["state"] for d in chain["deployments"]] == ["succeeded"]
    assert {a["stage"] for a in chain["approvals"]} >= {"repository", "release", "deployment"}
    assert any("NOT a live repository" in i for i in report["integrations"])
    assert any("NOT a live deployment" in i for i in report["integrations"])

    # Every sandbox execution was approved through its owning system and ran without network.
    jobs = ok(client.get(f"{p}/sandbox/executions?limit=200", headers=h))["items"]
    assert jobs and all(j["network"]["mode"] == "none" for j in jobs)
    sources = {(j["approval_source"] or "").split(":")[0] for j in jobs}
    assert sources >= {"quality_plan", "recovery", "delivery"}  # each job traces to the approval that authorized it
    # Owned runs are labelled with their owning system; generic ones are not.
    runs = ok(client.get(f"{p}/runs?limit=100", headers=h))["items"]
    owners = {r["workflow_type"]: r["managed_by"] for r in runs}
    assert owners["quality_verification"] == "quality" and owners["repository_delivery"] == "delivery"
    assert owners["recovery_repair"] == "recovery" and owners["sandbox_execution"] == "sandbox"
    assert owners["engineering_brief"] is None and owners["repository_analysis"] is None
    # The audit trail records every human decision under the deciding user.
    actions = [a["action"] for a in ok(client.get(f"/platform/projects/{project.id}/audit-logs", headers=h))]
    for action in (
        "recovery.proposal.approved",
        "delivery.changeset.approved",
        "delivery.release.approved",
        "delivery.deployment.approved",
    ):
        assert action in actions, action
