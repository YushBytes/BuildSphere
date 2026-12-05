"""
Captures Quality Guardian, Assembly Sandbox, Recovery Engine, Delivery Platform and Agent Runtime responses for the
frontend (opt-in). Fake runtime, fake LLM and deterministic fake delivery providers only.
"""

from tests.agents.conftest import call, final
from tests.delivery.conftest import (  # noqa: F401
    CHANGE,
    REPO,
    approve_changeset,
    auth,
    client,
    connect,
    db,
    delivery,
    deploy,
    emulator,
    open_case,
    organization,
    project,
    pushed_case,
    put_policy,
    quality_on_workspace,
    registry,
    released,
    sandbox_env,
    setup_delivery,
    target_env,
    user,
    verified_revision,
    wired,
)
from tests.delivery.conftest import base as dbase
from tests.recovery.conftest import (
    LINT_REPO,
    approve_current,
    findings,
    lint_from_files,
    make_snapshot,
    quality_run,
    start_and_finish,
)
from tests.recovery.conftest import base as rbase
from tests.recovery.conftest import open_case as open_recovery
from tests.workflow_support import run_until_settled

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_delivery_quality_sandbox_agents(client, db, project, user, delivery, wired):  # noqa: F811
    h, pid = auth(user.id), project.id
    q, s, d = f"/v1/projects/{pid}/quality", f"/v1/projects/{pid}/sandbox", dbase(project)

    # Delivery: a pushed case with a release, a successful dev deployment and a production plan awaiting approval.
    ctx, case = pushed_case(client, db, project, user)
    rel = released(client, project, user, case)
    dev = target_env(client, project, user, target="fake-dev", env="dev")
    deploy(client, project, user, case["id"], rel["id"], dev["environment"]["id"])
    client.post(f"{d}/releases/{rel['id']}/approval", headers=h, json={"artifact_sha256": rel["artifact_sha256"]})
    prod = target_env(
        client,
        project,
        user,
        target="fake-prod",
        env="production",
        kind="production",
        requires_approval=True,
        deployers="admins",
    )
    pending_dep = deploy(client, project, user, case["id"], rel["id"], prod["environment"]["id"]).json()
    save("delivery_deployment_awaiting", pending_dep)
    # A second case waiting for its change-set approval.
    snap2, ws2, rev2 = verified_revision(db, project, CHANGE, {**REPO, "docs/notes.md": "notes\n"})
    q2 = quality_on_workspace(client, project, user, ws2, rev2)
    repo2 = connect(client, project, user, "acme", f"svc-capture-{snap2.id[:8]}", snap2.id)
    put_policy(client, project, user, ctx["repo"]["full_name"])
    client.put(
        f"{d}/policies",
        headers=h,
        json={
            "document": {
                "allowed_repositories": [ctx["repo"]["full_name"], repo2["full_name"]],
                "required_quality_profile": "quick",
                "allowed_targets": ["fake-dev", "fake-prod"],
                "allowed_environments": ["dev", "production"],
            }
        },
    )
    ctx2 = {"quality": q2, "repo": repo2, "snapshot": snap2}
    waiting = open_case(
        client, project, user, {"quality_run_id": ctx2["quality"]["id"], "repository_id": ctx2["repo"]["id"]}
    )
    save("delivery_case_awaiting", waiting)
    save("delivery_changeset_awaiting", client.get(f"{d}/cases/{waiting['id']}/changeset", headers=h))

    save("delivery_capabilities", client.get(f"{d}/capabilities", headers=h))
    save("delivery_policies", client.get(f"{d}/policies", headers=h))
    save("delivery_repositories", client.get(f"{d}/repositories", headers=h))
    save("delivery_branches", client.get(f"{d}/repositories/{ctx['repo']['id']}/branches", headers=h))
    save("delivery_cases", client.get(f"{d}/cases", headers=h))
    save("delivery_case", client.get(f"{d}/cases/{case['id']}", headers=h))
    save("delivery_case_events", client.get(f"{d}/cases/{case['id']}/events", headers=h))
    save("delivery_changeset", client.get(f"{d}/cases/{case['id']}/changeset", headers=h))
    save("delivery_report", client.get(f"{d}/cases/{case['id']}/report", headers=h))
    md = client.get(f"{d}/cases/{case['id']}/report?format=markdown", headers=h)
    save("delivery_report_markdown", {"markdown": md.text})
    save("delivery_reports", client.get(f"{d}/cases/{case['id']}/reports", headers=h))
    save("delivery_releases", client.get(f"{d}/releases", headers=h))
    save("delivery_release", client.get(f"{d}/releases/{rel['id']}", headers=h))
    save("delivery_provenance", client.get(f"{d}/releases/{rel['id']}/provenance", headers=h))
    save("delivery_targets", client.get(f"{d}/targets", headers=h))
    save("delivery_environments", client.get(f"{d}/environments", headers=h))
    save("delivery_secret_refs", client.get(f"{d}/secret-refs", headers=h))
    deps = save("delivery_deployments", client.get(f"{d}/deployments", headers=h))
    ok = next(x for x in deps["items"] if x["state"] == "succeeded")
    save("delivery_deployment", client.get(f"{d}/deployments/{ok['id']}", headers=h))
    save("delivery_history", client.get(f"{d}/history", headers=h))

    # Quality Guardian.
    runs = save("quality_runs", client.get(f"{q}/runs", headers=h))
    qid = runs["items"][0]["id"] if isinstance(runs, dict) else runs[0]["id"]
    save("quality_run", client.get(f"{q}/runs/{qid}", headers=h))
    for part in ("gate", "checks", "findings", "plan", "evidence", "tests", "secrets", "dependencies", "architecture"):
        r = client.get(f"{q}/runs/{qid}/{part}", headers=h)
        if r.status_code == 200:
            save(f"quality_{part}", r)
    save("quality_report", client.get(f"{q}/runs/{qid}/report", headers=h))
    save("quality_capabilities", client.get(f"{q}/capabilities", headers=h))
    save("quality_profiles", client.get(f"{q}/profiles", headers=h))
    # A quality run waiting for plan approval.
    r = client.post(f"{q}/runs", headers=h, json={"snapshot_id": ctx2["snapshot"].id, "profile": "quick"})
    from tests.quality.conftest import drive

    drive(registry(), r.json()["run_id"])
    save("quality_run_awaiting", client.get(f"{q}/runs/{r.json()['id']}", headers=h))
    save("quality_plan_awaiting", client.get(f"{q}/runs/{r.json()['id']}/plan", headers=h))

    # Assembly Sandbox.
    save("sandbox_workspaces", client.get(f"{s}/workspaces", headers=h))
    execs = save("sandbox_executions", client.get(f"{s}/executions", headers=h))
    items = execs["items"] if isinstance(execs, dict) else execs
    job = items[0]
    save("sandbox_execution", client.get(f"{s}/executions/{job['id']}", headers=h))
    logs = client.get(f"{s}/executions/{job['id']}/logs", headers=h)
    save("sandbox_logs", {"content_type": logs.headers.get("content-type"), "body": logs.text[:20000]})
    save("sandbox_artifacts", client.get(f"{s}/executions/{job['id']}/artifacts", headers=h))
    ws = client.post(f"{s}/workspaces", headers=h, json={"snapshot_id": ctx2["snapshot"].id}).json()
    save("sandbox_workspace", client.get(f"{s}/workspaces/{ws['id']}", headers=h))
    save("sandbox_workspace_files", client.get(f"{s}/workspaces/{ws['id']}/files", headers=h))
    pending = client.post(
        f"{s}/executions",
        headers=h,
        json={
            "workspace_id": ws["id"],
            "workspace_revision": ws["revision_sha256"],
            "image": "python-3.12",
            "command": ["python", "-m", "pytest", "-q"],
            "purpose": "test",
        },
    )
    run_until_settled(registry(), pending.json()["run_id"]) if pending.status_code == 202 else None
    save("sandbox_execution_awaiting", client.get(f"{s}/executions/{pending.json()['id']}", headers=h))

    # Agent Runtime: the Release Analyst on the waiting case (fake LLM, metered).
    wired["llm"].scripts["release_analyst"] = [
        call("delivery.get_case"),
        final(
            summary="Adds sub() and app/extra.py.",
            recommendation="ready_for_human_review",
            risks=[{"statement": "new module", "severity": "low", "evidence": ["app/extra.py"]}],
        ),
    ]
    ex = client.post(
        f"/v1/projects/{pid}/agent-executions",
        headers=h,
        json={"agent_id": "release_analyst", "input": {"case_id": waiting["id"]}},
    ).json()
    run_until_settled(registry(), ex["run_id"])
    save("agent_executions", client.get(f"/v1/projects/{pid}/agent-executions", headers=h))
    save("agent_execution", client.get(f"/v1/projects/{pid}/agent-executions/{ex['execution_id']}", headers=h))
    save("agent_actions", client.get(f"/v1/projects/{pid}/agent-executions/{ex['execution_id']}/actions", headers=h))
    save(
        "agent_approvals", client.get(f"/v1/projects/{pid}/agent-executions/{ex['execution_id']}/approvals", headers=h)
    )
    save("agent_project_approvals", client.get(f"/v1/projects/{pid}/agent-approvals", headers=h))  # Phase 11


def test_capture_recovery(client, db, project, user, delivery):  # noqa: F811
    h = auth(user.id)
    delivery.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    qr = quality_run(client, project, user, snap.id)
    target = findings(client, project, user, qr["id"], check_id="lint")
    case = open_recovery(client, project, user, {"quality_run_id": qr["id"], "finding_ids": [target[0]["id"]]})
    pid_ = case["current_proposal_id"]
    client.post(f"{rbase(project)}/cases/{case['id']}/proposals/{pid_}/request-approval", headers=h)
    save("recovery_case_awaiting", client.get(f"{rbase(project)}/cases/{case['id']}", headers=h))
    save("recovery_proposal", client.get(f"{rbase(project)}/cases/{case['id']}/proposals/{pid_}", headers=h))
    save("recovery_proposals", client.get(f"{rbase(project)}/cases/{case['id']}/proposals", headers=h))
    save("recovery_diagnosis", client.get(f"{rbase(project)}/cases/{case['id']}/diagnosis", headers=h))
    approve_current(client, project, user, client.get(f"{rbase(project)}/cases/{case['id']}", headers=h).json())
    start_and_finish(client, project, user, case["id"])
    save("recovery_cases", client.get(f"{rbase(project)}/cases", headers=h))
    save("recovery_case", client.get(f"{rbase(project)}/cases/{case['id']}", headers=h))
    save("recovery_events", client.get(f"{rbase(project)}/cases/{case['id']}/events", headers=h))
    save("recovery_files", client.get(f"{rbase(project)}/cases/{case['id']}/files", headers=h))
    save("recovery_verification", client.get(f"{rbase(project)}/cases/{case['id']}/verification", headers=h))
    save("recovery_comparison", client.get(f"{rbase(project)}/cases/{case['id']}/comparison", headers=h))
    save("recovery_report", client.get(f"{rbase(project)}/cases/{case['id']}/report?kind=repair", headers=h))
    save("recovery_policies", client.get(f"{rbase(project)}/policies", headers=h))
    save("recovery_history", client.get(f"{rbase(project)}/history", headers=h))
