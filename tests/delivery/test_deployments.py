"""Releases, deployments, approvals, health and rollback with the deterministic FAKE deployment provider."""

from .conftest import auth, base, deploy, drive_all, pushed_case, registry, released, target_env


def _deployable(client, db, project, user, **kw):
    ctx, case = pushed_case(client, db, project, user, **kw)
    rel = released(client, project, user, case)
    assert rel["state"] == "ready", rel
    return ctx, case, rel


def _member(db, project, other_user):
    from src.platform.repositories import organizations as orgs

    orgs.add_member(db, organization_id=project.organization_id, user_id=other_user.id, role="member")
    db.commit()


def test_production_needs_approved_release_and_explicit_plan_approval(client, db, project, user, other_user, delivery):
    _, case, rel = _deployable(client, db, project, user)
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
    env_id = prod["environment"]["id"]
    r = deploy(client, project, user, case["id"], rel["id"], env_id)
    assert r.status_code == 409 and r.json()["code"] == "release_not_approved"
    bad = client.post(
        f"{base(project)}/releases/{rel['id']}/approval", headers=auth(user.id), json={"artifact_sha256": "0" * 64}
    )
    assert bad.status_code == 409
    ok = client.post(
        f"{base(project)}/releases/{rel['id']}/approval",
        headers=auth(user.id),
        json={"artifact_sha256": rel["artifact_sha256"]},
    )
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    _member(db, project, other_user)
    member_deploy = deploy(client, project, other_user, case["id"], rel["id"], env_id, drive=False)
    assert member_deploy.status_code == 403
    d = deploy(client, project, user, case["id"], rel["id"], env_id).json()
    assert d["state"] == "awaiting_approval", d
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "AWAITING_APPROVAL" and c["stage"] == "deployment"
    denied = client.post(
        f"{base(project)}/deployments/{d['id']}/approval",
        headers=auth(other_user.id),
        json={"decision": "approved", "plan_sha256": d["plan_sha256"]},
    )
    assert denied.status_code == 403
    wrong = client.post(
        f"{base(project)}/deployments/{d['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": "f" * 64},
    )
    assert wrong.status_code == 409 and wrong.json()["code"] == "plan_mismatch"
    a = client.post(
        f"{base(project)}/deployments/{d['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": d["plan_sha256"]},
    )
    assert a.status_code == 200, a.text
    drive_all(registry(), d["run_id"])
    final = client.get(f"{base(project)}/deployments/{d['id']}", headers=auth(user.id)).json()
    assert final["state"] == "succeeded" and final["approval_id"] == a.json()["approval"]["id"]


def test_member_can_deploy_to_member_environment(client, db, project, user, other_user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    dev = target_env(client, project, user, target="fake-dev", env="dev", deployers="members")
    _member(db, project, other_user)
    d = deploy(client, project, other_user, case["id"], rel["id"], dev["environment"]["id"])
    assert d.status_code == 200 and d.json()["state"] == "succeeded"


def test_rejected_deployment_plan_leaves_artifact_deployable(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    stg = target_env(client, project, user, target="fake-dev", env="staging", kind="staging", requires_approval=True)
    d = deploy(client, project, user, case["id"], rel["id"], stg["environment"]["id"]).json()
    rj = client.post(
        f"{base(project)}/deployments/{d['id']}/approval",
        headers=auth(user.id),
        json={"decision": "rejected", "plan_sha256": d["plan_sha256"]},
    )
    assert rj.status_code == 200 and rj.json()["state"] == "rejected"
    drive_all(registry(), d["run_id"])
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "REJECTED" and c["stage"] == "deployment"
    again = deploy(client, project, user, case["id"], rel["id"], stg["environment"]["id"], drive=False)
    assert again.status_code == 200 and again.json()["state"] in ("planned", "awaiting_approval")


def test_failed_health_check_then_automatic_rollback(client, db, project, user, delivery):
    from src.delivery.models import DeliveryTarget

    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-dev", env="dev", rollback="automatic_on_failed_health")
    first = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert first["state"] == "succeeded"
    t = db.get(DeliveryTarget, env["target"]["id"])
    t.config = {"fake": {"health": "unhealthy"}}
    db.commit()
    second = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert second["state"] == "rolled_back", second
    assert second["health"]["status"] == "FAIL"
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "ROLLED_BACK"
    deps = client.get(f"{base(project)}/deployments", headers=auth(user.id)).json()["items"]
    rb = [x for x in deps if x["kind"] == "rollback"]
    assert len(rb) == 1 and rb[0]["state"] == "succeeded" and rb[0]["rollback_of_id"] == second["id"]
    assert rb[0]["status_detail"]["limitations"]


def test_failed_health_without_previous_deployment_stays_failed(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(
        client,
        project,
        user,
        target="fake-bad",
        env="dev-bad",
        fake={"health": "unhealthy"},
        rollback="automatic_on_failed_health",
    )
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "failed" and d["health"]["status"] == "FAIL"
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "FAILED" and c["failure_code"] == "HEALTH_CHECK_FAILED"


def test_manual_rollback_requires_previous_deployment(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-dev", env="dev")
    first = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    none = client.post(
        f"{base(project)}/deployments/{first['id']}/rollback",
        headers=auth(user.id),
        json={"reason": "testing rollback"},
    )
    assert none.status_code == 409 and none.json()["code"] == "rollback_target_missing"
    second = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    ok = client.post(
        f"{base(project)}/deployments/{second['id']}/rollback",
        headers=auth(user.id),
        json={"reason": "operator requested rollback"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["case"]["state"] == "ROLLED_BACK" and ok.json()["limitations"]
    rep = client.get(f"{base(project)}/cases/{case['id']}/report?kind=deployment", headers=auth(user.id))
    assert rep.status_code == 200 and any(d["kind"] == "rollback" for d in rep.json()["chain"]["deployments"])


def test_health_unavailable_is_incomplete_not_success(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-blind", env="dev-blind", fake={"health": "unavailable"})
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "needs_review" and d["health"]["status"] == "INCOMPLETE"
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "NEEDS_HUMAN_REVIEW" and c["failure_code"] == "HEALTH_INCOMPLETE"


def test_http_health_check_uses_registered_hosts(client, db, project, user, delivery, monkeypatch):
    from src.delivery import health
    from src.workflows import delivery as dw

    calls = []

    def fetch(host, address, port, path, timeout):
        calls.append((host, address, path))
        return health.HttpResult(200, b"ok")

    monkeypatch.setattr(
        dw,
        "HTTP_HEALTH_CHECK",
        lambda url, hosts: health.check(url, hosts, resolver=lambda h, p: ["93.184.216.34"], fetch=fetch),
    )
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(
        client,
        project,
        user,
        target="fake-dev",
        env="dev",
        health_url="https://app.example.com/healthz",
        allowed_hosts=["app.example.com"],
    )
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "succeeded" and calls == [("app.example.com", "93.184.216.34", "/healthz")]
    assert {c["kind"] for c in d["health"]["checks"]} == {"provider", "http"}


def test_target_health_url_must_be_registered_host(client, project, user, delivery):
    r = client.post(
        f"{base(project)}/targets",
        headers=auth(user.id),
        json={
            "name": "fake-dev",
            "provider": "fake",
            "health_url": "https://evil.example.net/x",
            "allowed_hosts": ["app.example.com"],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "host_not_allowed"
    r = client.post(
        f"{base(project)}/targets",
        headers=auth(user.id),
        json={
            "name": "fake-dev",
            "provider": "fake",
            "health_url": "http://app.example.com/x",
            "allowed_hosts": ["app.example.com"],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "insecure_url"


def test_failed_provider_deployment(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-bad", env="dev-bad", fake={"status": "failed"})
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "failed" and d["status_detail"]["code"] == "DEPLOYMENT_FAILED"


def test_secrets_fail_closed_without_a_provider(client, db, project, user, delivery, sandbox_env):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-dev", env="dev")
    r = client.post(
        f"{base(project)}/secret-refs",
        headers=auth(user.id),
        json={
            "name": "API_KEY",
            "environment_id": env["environment"]["id"],
            "provider": "dev_env",
            "locator": "env:BUILDSPHERE_DEV_SECRET_API_KEY",
        },
    )
    assert r.status_code == 201 and r.json()["value"] is None
    sandbox_env(DELIVERY_SECRET_PROVIDER="disabled")
    d = deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"]).json()
    assert d["state"] == "failed" and d["status_detail"]["code"] == "SECRET_PROVIDER_UNAVAILABLE"
    assert d["provider_deployment_id"] is None  # nothing was deployed


def test_secret_references_reject_values_and_non_dev_scopes(client, db, project, user, delivery):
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
    r = client.post(
        f"{base(project)}/secret-refs",
        headers=auth(user.id),
        json={
            "name": "API_KEY",
            "environment_id": prod["environment"]["id"],
            "provider": "dev_env",
            "locator": "env:BUILDSPHERE_DEV_SECRET_API_KEY",
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "dev_reference_not_allowed"
    dev = target_env(client, project, user, target="fake-dev", env="dev")
    r = client.post(
        f"{base(project)}/secret-refs",
        headers=auth(user.id),
        json={
            "name": "DB",
            "environment_id": dev["environment"]["id"],
            "provider": "dev_env",
            "locator": "env:DATABASE_URL",
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "invalid_secret_reference"
    t = client.post(
        f"{base(project)}/targets",
        headers=auth(user.id),
        json={"name": "fake-x", "provider": "fake", "config": {"token": "abc"}},
    )
    assert t.status_code == 422
    p = client.post(
        f"{base(project)}/environments",
        headers=auth(user.id),
        json={"name": "prod2", "kind": "production", "target_id": dev["target"]["id"], "requires_approval": False},
    )
    assert p.status_code == 422 and p.json()["code"] == "production_requires_approval"


def test_build_failure_marks_release_failed(client, db, project, user, delivery):
    _, case = pushed_case(client, db, project, user, changes={"app/broken.py": "def oops(:\n"})
    rel = released(client, project, user, case)
    assert rel["state"] == "failed" and rel["failure_code"] == "BUILD_FAILED"
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "FAILED" and "compile_errors" in c["failure_message"]


def test_duplicate_release_and_version_policy(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    assert rel["version"] == f"commit-{case['commit_sha'][:12]}"
    dup = client.post(f"{base(project)}/cases/{case['id']}/releases", json={}, headers=auth(user.id))
    assert dup.status_code == 409


def test_stored_reports_preserve_the_chain(client, db, project, user, delivery):
    _, case, rel = _deployable(client, db, project, user)
    env = target_env(client, project, user, target="fake-dev", env="dev")
    deploy(client, project, user, case["id"], rel["id"], env["environment"]["id"])
    kinds = {
        (r["kind"], r["format"])
        for r in client.get(f"{base(project)}/cases/{case['id']}/reports", headers=auth(user.id)).json()["items"]
    }
    assert {("repository", "json"), ("release", "markdown"), ("deployment", "json")} <= kinds
    md = client.get(
        f"{base(project)}/cases/{case['id']}/report?kind=deployment&format=markdown", headers=auth(user.id)
    ).text
    for heading in (
        "## Source",
        "## Quality",
        "## Recovery",
        "## Approvals",
        "## Repository",
        "## Releases",
        "## Deployments",
        "## Limitations",
    ):
        assert heading in md
    assert case["commit_sha"] in md and rel["artifact_sha256"] in md
