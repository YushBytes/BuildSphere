"""
Cross-system orchestration, integrity and failure paths (Phase 11), on the real composed backend.

- Workflow ownership: generic Boom cancel/resume cannot bypass a domain system's state and authorization.
- Missed wake-ups are recovered by reconciliation; duplicate wake-ups and replayed decisions change nothing.
- Integrity fails closed: tampered artifacts, a tampered verified-input manifest, missing evidence and an
  insufficient quality profile all stop the lifecycle before anything is written or deployed.
- Unavailable providers and LLM failures never produce success and leave other systems' state intact.
"""

from pathlib import Path

from src.llm import LLMTimeoutError
from src.platform.artifacts.service import _blob_relative, _root
from src.platform.workspace import project_root
from tests.agents.conftest import call, final
from tests.delivery.conftest import (
    REPO,
    connect,
    deploy,
    fake_repo,
    open_case,
    pushed_case,
    put_policy,
    quality_on_workspace,
    released,
    setup_delivery,
    target_env,
    verified_revision,
)

from .conftest import auth, ok


def _tamper(project, sha256: str) -> None:
    path = Path(project_root(_root(), project.organization_id, project.id)) / _blob_relative(sha256)
    path.write_bytes(path.read_bytes() + b"tampered")


def _analyst(system, client, project, user, case_id, script):
    system.llm.scripts["release_analyst"] = script
    ex = ok(
        client.post(
            f"/v1/projects/{project.id}/agent-executions",
            headers=auth(user.id),
            json={"agent_id": "release_analyst", "input": {"case_id": case_id}},
        ),
        202,
    )
    return ex


# ── orchestration boundaries ─────────────────────────────────────────────────────────────────────────────────


def test_generic_run_controls_cannot_bypass_domain_systems(client, system, db, project, user):
    h, p = auth(user.id), f"/v1/projects/{project.id}"
    ctx, case = pushed_case(client, db, project, user)
    rel = ok(client.post(f"{p}/delivery/cases/{case['id']}/releases", json={}, headers=h), 202)
    # The release build run belongs to Delivery: the generic endpoints refuse it and say where to go instead.
    for action in ("cancel", "resume"):
        r = client.post(f"{p}/runs/{rel['build_run_id']}/{action}", headers=h)
        assert r.status_code == 409 and r.json()["code"] == "managed_by_domain" and r.json()["managed_by"] == "delivery"
    assert ok(client.get(f"{p}/runs/{rel['build_run_id']}", headers=h))["managed_by"] == "delivery"
    quality_run = ctx["quality"]["run_id"]
    assert client.post(f"{p}/runs/{quality_run}/cancel", headers=h).json()["code"] == "managed_by_domain"
    # The owning system's action cancels consistently: case, release, runs.
    ok(client.post(f"{p}/delivery/cases/{case['id']}/cancel", json={"reason": "stop before the build"}, headers=h))
    system.drive(rel["build_run_id"])
    assert ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))["state"] == "CANCELLED"
    release = ok(client.get(f"{p}/delivery/releases/{rel['id']}", headers=h))
    assert release["state"] == "cancelled" and release["artifact_sha256"] is None
    assert ok(client.get(f"{p}/runs/{rel['build_run_id']}", headers=h))["status"] == "cancelled"
    # Generic runs (agents, briefs, plans, imports) keep the generic controls.
    ex = _analyst(
        system,
        client,
        project,
        user,
        case["id"],
        [call("delivery.get_case"), final(summary="x", recommendation="insufficient_evidence")],
    )
    assert ok(client.post(f"{p}/runs/{ex['run_id']}/cancel", headers=h))["managed_by"] is None
    system.drive(ex["run_id"])
    assert ok(client.get(f"{p}/agent-executions/{ex['execution_id']}", headers=h))["status"] == "cancelled"


def test_a_missed_wakeup_is_recovered_by_reconciliation(client, system, db, project, user, monkeypatch):
    from src.workflows import delivery as dw

    h, p = auth(user.id), f"/v1/projects/{project.id}"
    ctx = setup_delivery(client, db, project, user)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    changeset = ok(client.get(f"{p}/delivery/cases/{case['id']}/changeset", headers=h))
    # The approval is recorded, but the wake-up is lost (as if the process died right after the commit).
    with monkeypatch.context() as m:
        m.setattr(dw, "release_waiting", lambda *a, **k: False)
        ok(
            client.post(
                f"{p}/delivery/cases/{case['id']}/approval",
                headers=h,
                json={"decision": "approved", "changeset_sha256": changeset["changeset_sha256"]},
            )
        )
    system.drive(case["validation_run_id"])
    assert ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))["state"] == "APPROVED"  # parked, not lost
    woken = ok(client.post(f"{p}/delivery/reconcile", headers=h))["woken"]
    assert f"{case['id']}:approval" in woken
    system.drive(case["validation_run_id"])
    pushed = ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))
    assert pushed["state"] == "PUSHED"
    # Duplicate wake-ups and replayed decisions are harmless: nothing is committed twice.
    assert ok(client.post(f"{p}/delivery/reconcile", headers=h))["woken"] == []
    for reconcile in ("quality", "recovery", "sandbox"):
        assert client.post(f"{p}/{reconcile}/reconcile", headers=h).status_code in (200, 202)
    replay = client.post(
        f"{p}/delivery/cases/{case['id']}/approval",
        headers=h,
        json={"decision": "approved", "changeset_sha256": changeset["changeset_sha256"]},
    )
    assert replay.status_code == 409
    head = fake_repo().branch(ctx["owner"], ctx["name"], pushed["branch"])
    assert head.sha == pushed["commit_sha"] and fake_repo().commit(ctx["owner"], ctx["name"], head.sha).parents == (
        pushed["base_head_sha"],
    )


# ── integrity ────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_tampered_release_artifact_is_never_deployed(client, system, db, project, user):
    h, p = auth(user.id), f"/v1/projects/{project.id}"
    _, case = pushed_case(client, db, project, user)
    rel = released(client, project, user, case)
    assert rel["state"] == "ready"
    _tamper(project, rel["artifact_sha256"])
    assert client.get(f"{p}/delivery/releases/{rel['id']}/artifact", headers=h).status_code == 409
    env = target_env(client, project, user, target="fake-dev", env="dev")
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "failed" and d["status_detail"]["code"] == "ARTIFACT_INTEGRITY_FAILED"
    assert d["provider_deployment_id"] is None  # the provider was never called


def test_a_tampered_change_set_or_verified_input_fails_closed(client, system, db, project, user):
    h, p = auth(user.id), f"/v1/projects/{project.id}"
    ctx = setup_delivery(client, db, project, user)
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    report = ok(client.get(f"{p}/delivery/cases/{case['id']}/report", headers=h))
    cs_id = report["chain"]["repository"]["changeset_artifact_id"]
    cs = ok(client.get(f"{p}/artifacts/{cs_id}", headers=h))
    _tamper(project, cs["sha256"])
    r = client.get(f"{p}/delivery/cases/{case['id']}/changeset", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "artifact_integrity_failed"
    # A tampered verified-input manifest: the next delivery from that quality run cannot establish its revision.
    manifest = next(
        a
        for a in ok(client.get(f"{p}/artifacts?limit=200", headers=h))["items"]
        if a["artifact_type"] == "quality_input_manifest"
        and a["metadata"].get("quality_run_id") == ctx["quality"]["id"]
    )
    _tamper(project, manifest["sha256"])
    again = open_case(
        client,
        project,
        user,
        {
            "quality_run_id": ctx["quality"]["id"],
            "repository_id": ctx["repo"]["id"],
            "branch": "buildsphere/second-attempt",
        },
    )
    assert again["state"] == "REJECTED" and again["failure_code"] == "SOURCE_REVISION_INVALID"


def test_missing_evidence_and_an_insufficient_profile_block_delivery(client, system, db, project, user):
    system.emulator.scripts["build.python"] = None  # the build harness produces no report: evidence is missing
    ctx = setup_delivery(client, db, project, user)
    assert ctx["quality"]["gate_outcome"] in ("INCOMPLETE", "BLOCKED", "FAIL")
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    assert case["state"] == "REJECTED" and case["failure_code"] == "QUALITY_GATE_NOT_PASSED"
    assert fake_repo().branch(ctx["owner"], ctx["name"], case["branch"]) is None
    # A run with a weaker profile than the policy demands is not deliverable either.
    system.emulator.scripts.pop("build.python")
    snap2, ws2, rev2 = verified_revision(db, project, {"app/other.py": "X = 2\n"}, {**REPO, "docs/b.md": "b\n"})
    q2 = quality_on_workspace(client, project, user, ws2, rev2)  # profile quick
    repo2 = connect(client, project, user, "acme", f"svc-profile-{snap2.id[:8]}", snap2.id)
    put_policy(client, project, user, repo2["full_name"], required_quality_profile="standard")
    case2 = open_case(client, project, user, {"quality_run_id": q2["id"], "repository_id": repo2["id"]})
    assert case2["state"] == "REJECTED" and case2["failure_code"] == "QUALITY_PROFILE_INSUFFICIENT"


# ── unavailable providers and LLM failures ───────────────────────────────────────────────────────────────────


def test_unavailable_providers_and_llm_failures_never_succeed(client, system, db, project, user, sandbox_env):
    h, p = auth(user.id), f"/v1/projects/{project.id}"
    _, case = pushed_case(client, db, project, user)
    rel = released(client, project, user, case)
    env = target_env(client, project, user, target="fake-dev", env="dev")
    # An LLM timeout fails the agent execution; the delivery is untouched and nothing is approved.
    ex = _analyst(
        system,
        client,
        project,
        user,
        case["id"],
        [LLMTimeoutError("slow"), LLMTimeoutError("slow"), LLMTimeoutError("slow")],
    )
    system.drive(ex["run_id"])
    result = ok(client.get(f"{p}/agent-executions/{ex['execution_id']}", headers=h))
    assert result["status"] == "failed" and result["output"] is None
    assert ok(client.get(f"{p}/delivery/cases/{case['id']}", headers=h))["state"] == "ARTIFACT_READY"
    # With the deployment provider unavailable, no deployment is created (nothing is presented as deployed).
    sandbox_env(DELIVERY_FAKE_PROVIDERS="false")
    r = client.post(
        f"{p}/delivery/cases/{case['id']}/deployments",
        headers=h,
        json={"release_id": rel["id"], "environment_id": env["environment"]["id"]},
    )
    assert r.status_code == 422 and r.json()["code"] == "provider_unavailable"
    assert ok(client.get(f"{p}/delivery/deployments", headers=h))["items"] == []
    caps = ok(client.get(f"{p}/delivery/capabilities", headers=h))
    assert caps["deployment_providers"]["fake"]["available"] is False and caps["live_deployment_providers"] == []


def test_rejected_repair_is_never_delivered(client, system, db, project, user):
    """Recovery proposal rejection -> the unverified revision cannot be delivered."""
    from tests.recovery.conftest import LINT_REPO, findings, lint_from_files, make_snapshot, quality_run
    from tests.recovery.conftest import open_case as open_recovery

    h, p = auth(user.id), f"/v1/projects/{project.id}"
    system.emulator.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    target = findings(client, project, user, q["id"], check_id="lint")[0]
    rc = open_recovery(client, project, user, {"quality_run_id": q["id"], "finding_ids": [target["id"]]})
    proposal = ok(client.get(f"{p}/recovery/cases/{rc['id']}/proposals/{rc['current_proposal_id']}", headers=h))
    base = f"{p}/recovery/cases/{rc['id']}/proposals/{proposal['id']}"
    ok(client.post(f"{base}/request-approval", headers=h))
    ok(
        client.post(
            f"{base}/approval", headers=h, json={"decision": "rejected", "proposal_sha256": proposal["proposal_sha256"]}
        )
    )
    assert ok(client.get(f"{p}/recovery/cases/{rc['id']}", headers=h))["state"] == "REJECTED"
    assert client.post(f"{p}/recovery/cases/{rc['id']}/start", headers=h).status_code == 409  # nothing is applied
    jobs = ok(client.get(f"{p}/sandbox/executions", headers=h))["items"]
    assert not any((j["approval_source"] or "").startswith("recovery:") for j in jobs)
    ctx = setup_delivery(client, db, project, user)  # a repository to deliver to
    case = open_case(
        client,
        project,
        user,
        {"quality_run_id": q["id"], "recovery_case_id": rc["id"], "repository_id": ctx["repo"]["id"]},
    )
    codes = {x["code"] for x in case["eligibility"]["problems"]}
    assert case["state"] == "REJECTED" and {"QUALITY_GATE_NOT_PASSED", "RECOVERY_NOT_VERIFIED"} <= codes
