"""Delivery eligibility, change-set and repository failure paths (fake providers; no live services)."""

from .conftest import (
    approve_changeset,
    auth,
    base,
    connect,
    drive_all,
    fake_repo,
    get_case,
    open_case,
    put_policy,
    quality_on_workspace,
    registry,
    setup_delivery,
    unique_repo,
    verified_revision,
)


def _case(client, project, user, ctx, **body):
    return open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"], **body}
    )


def _member(db, project, other_user):
    from src.platform.repositories import organizations as orgs

    orgs.add_member(db, organization_id=project.organization_id, user_id=other_user.id, role="member")
    db.commit()


def failing_lint(params, inputs):
    return {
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
                "end_location": {"row": 1, "column": 10},
            }
        ],
    }


def test_failed_gate_blocks_delivery(client, db, project, user, delivery):
    delivery.scripts["lint.ruff"] = failing_lint
    ctx = setup_delivery(client, db, project, user)
    assert ctx["quality"]["gate_outcome"] == "FAIL"
    case = _case(client, project, user, ctx)
    assert case["state"] == "REJECTED" and case["failure_code"] == "QUALITY_GATE_NOT_PASSED"
    assert fake_repo().branch(ctx["owner"], ctx["name"], case["branch"]) is None


def test_gate_waiver_needs_policy_admin_and_reason_and_is_audited(client, db, project, user, other_user, delivery):
    from sqlalchemy import select

    from src.platform.models import AuditLog

    delivery.scripts["lint.ruff"] = failing_lint
    ctx = setup_delivery(client, db, project, user)
    reason = "accepted risk: lint-only finding reviewed by the release owner"
    body = {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"], "gate_waiver_reason": reason}
    r = client.post(f"{base(project)}/cases", json=body, headers=auth(user.id))
    assert r.status_code == 422 and r.json()["code"] == "waiver_not_allowed"
    put_policy(client, project, user, ctx["repo"]["full_name"], allow_gate_waiver=True)
    _member(db, project, other_user)
    r = client.post(f"{base(project)}/cases", json=body, headers=auth(other_user.id))
    assert r.status_code == 403 and r.json()["code"] == "waiver_requires_admin"
    short = client.post(f"{base(project)}/cases", json={**body, "gate_waiver_reason": "ok"}, headers=auth(user.id))
    assert short.status_code == 422
    case = open_case(client, project, user, body)
    assert case["state"] == "AWAITING_APPROVAL", case
    assert case["waiver"]["used"] is True and case["waiver"]["gate_outcome"] == "FAIL"
    actions = {a.action for a in db.execute(select(AuditLog).where(AuditLog.resource_id == case["id"])).scalars()}
    assert {"delivery.gate_waiver.requested", "delivery.gate_waiver.applied"} <= actions


def test_conflicting_target_change_needs_human_review(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    fake_repo().user_commit(
        ctx["owner"], ctx["name"], "main", {"app/core.py": b"def add(a, b):\n    return b + a\n"}, "someone else"
    )
    case = _case(client, project, user, ctx)
    assert case["state"] == "NEEDS_HUMAN_REVIEW" and case["failure_code"] == "CONFLICTS_DETECTED"
    cs = client.get(f"{base(project)}/cases/{case['id']}/changeset", headers=auth(user.id)).json()
    assert cs["conflicts"][0]["path"] == "app/core.py" and cs["verified"] is True


def test_unrelated_target_change_is_preserved(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    fake_repo().user_commit(ctx["owner"], ctx["name"], "main", {"docs/notes.md": b"hello\n"}, "docs")
    case = approve_changeset(client, project, user, _case(client, project, user, ctx))
    assert case["state"] == "PUSHED"
    assert fake_repo().read_file(ctx["owner"], ctx["name"], case["commit_sha"], "docs/notes.md") == b"hello\n"
    cs = client.get(f"{base(project)}/cases/{case['id']}/changeset", headers=auth(user.id)).json()
    assert "+def sub(a, b):" in cs["diffs"]["app/core.py"]


def test_target_moving_after_approval_invalidates_it(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    case = _case(client, project, user, ctx)
    assert case["state"] == "AWAITING_APPROVAL"
    fake_repo().user_commit(ctx["owner"], ctx["name"], "main", {"docs/late.md": b"late\n"}, "late change")
    case = approve_changeset(client, project, user, case)
    assert case["state"] == "NEEDS_HUMAN_REVIEW" and case["failure_code"] == "STALE_TARGET"
    assert case["approvals"][0]["invalidated_at"] is not None
    assert fake_repo().branch(ctx["owner"], ctx["name"], case["branch"]) is None
    r = client.post(f"{base(project)}/cases/{case['id']}/revalidate", headers=auth(user.id))
    assert r.status_code == 202, r.text
    drive_all(registry(), r.json()["run_id"])
    again = get_case(client, project, user, case["id"])
    assert again["state"] == "AWAITING_APPROVAL" and again["changeset_sha256"] != case["changeset_sha256"]


def test_rejected_push(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    case = _case(client, project, user, ctx)
    fake_repo().mutate(ctx["owner"], ctx["name"], lambda d: d["fail"].update({"create_branch": "REJECTED"}))
    case = approve_changeset(client, project, user, case)
    assert case["state"] == "FAILED" and case["failure_code"] == "PUSH_REJECTED"


def test_existing_branch_is_fast_forwarded_only(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    fake = fake_repo()
    main = fake.branch(ctx["owner"], ctx["name"], "main")
    fake.create_branch(ctx["owner"], ctx["name"], "buildsphere/release", main.sha)
    case = approve_changeset(
        client, project, user, _case(client, project, user, ctx, branch="buildsphere/release", branch_mode="existing")
    )
    assert case["state"] == "PUSHED"
    head = fake.branch(ctx["owner"], ctx["name"], "buildsphere/release")
    assert head.sha == case["commit_sha"] and fake.commit(ctx["owner"], ctx["name"], head.sha).parents == (main.sha,)


def test_default_branch_and_unlisted_branch_are_refused(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    case = _case(client, project, user, ctx, branch="main", branch_mode="existing")
    assert case["state"] == "REJECTED"
    codes = {p["code"] for p in case["eligibility"]["problems"]}
    assert "DEFAULT_BRANCH_NOT_ALLOWED" in codes
    other = _case(client, project, user, ctx, branch="feature/x")
    assert other["state"] == "REJECTED" and other["failure_code"] == "BRANCH_NOT_AUTHORIZED"


def test_unauthorized_repository_is_refused(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user)
    put_policy(client, project, user, "acme/other-repo")
    case = _case(client, project, user, ctx)
    assert case["state"] == "REJECTED" and case["failure_code"] == "REPOSITORY_NOT_AUTHORIZED"
    # Re-validation evaluates the current policy version, recorded on the case.
    put_policy(client, project, user, ctx["repo"]["full_name"])
    r = client.post(f"{base(project)}/cases/{case['id']}/revalidate", headers=auth(user.id))
    assert r.status_code == 202, r.text
    drive_all(registry(), r.json()["run_id"])
    again = get_case(client, project, user, case["id"])
    assert again["state"] == "AWAITING_APPROVAL" and again["policy_version"] != case["policy_version"]


def test_secret_in_change_blocks_transfer_even_under_a_waiver(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user, changes={"app/settings.py": 'AWS_KEY = "AKIAABCDEFGHIJKLMNOP"\n'})
    assert ctx["quality"]["gate_outcome"] == "FAIL"  # Quality Guardian's secret check already fails the gate
    case = _case(client, project, user, ctx)
    assert case["failure_code"] == "QUALITY_GATE_NOT_PASSED"
    put_policy(client, project, user, ctx["repo"]["full_name"], allow_gate_waiver=True)
    waived = _case(client, project, user, ctx, gate_waiver_reason="waiving the gate must not bypass secret scanning")
    assert waived["state"] == "REJECTED" and waived["failure_code"] == "SECRET_DETECTED"
    assert fake_repo().branch(ctx["owner"], ctx["name"], waived["branch"]) is None


def test_deletion_needs_policy(client, db, project, user, delivery):
    ctx = setup_delivery(client, db, project, user, changes={"README.md": None})
    case = _case(client, project, user, ctx)
    assert case["state"] == "REJECTED" and case["failure_code"] == "DELETIONS_NOT_ALLOWED"
    put_policy(client, project, user, ctx["repo"]["full_name"], allow_deletions=True)
    allowed = approve_changeset(client, project, user, _case(client, project, user, ctx))
    assert allowed["state"] == "PUSHED"
    assert fake_repo().read_file(ctx["owner"], ctx["name"], allowed["commit_sha"], "README.md") is None


def test_unchanged_revision_has_nothing_to_deliver(client, db, project, user, delivery):
    snap, ws_id, revision = verified_revision(db, project, {})
    q = quality_on_workspace(client, project, user, ws_id, revision)
    owner, name = unique_repo()
    repo = connect(client, project, user, owner, name, snap.id)
    put_policy(client, project, user, repo["full_name"])
    case = open_case(client, project, user, {"quality_run_id": q["id"], "repository_id": repo["id"]})
    assert case["state"] == "REJECTED" and case["failure_code"] == "NOTHING_TO_DELIVER"


def test_changeset_approval_requires_admin_and_exact_hash(client, db, project, user, other_user, delivery):
    ctx = setup_delivery(client, db, project, user)
    case = _case(client, project, user, ctx)
    _member(db, project, other_user)
    r = client.post(
        f"{base(project)}/cases/{case['id']}/approval",
        headers=auth(other_user.id),
        json={"decision": "approved", "changeset_sha256": case["changeset_sha256"]},
    )
    assert r.status_code == 403
    r = client.post(
        f"{base(project)}/cases/{case['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "changeset_sha256": "a" * 64},
    )
    assert r.status_code == 409 and r.json()["code"] == "changeset_mismatch"
    rejected = approve_changeset(client, project, user, case, decision="rejected")
    assert rejected["state"] == "REJECTED"
    assert fake_repo().branch(ctx["owner"], ctx["name"], case["branch"]) is None


def test_cancel_and_tenancy(client, db, project, user, other_user, delivery):
    ctx = setup_delivery(client, db, project, user)
    case = _case(client, project, user, ctx)
    assert client.get(f"{base(project)}/cases/{case['id']}", headers=auth(other_user.id)).status_code in (403, 404)
    r = client.post(f"{base(project)}/cases/{case['id']}/cancel", headers=auth(user.id), json={"reason": "no longer"})
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    again = client.post(f"{base(project)}/cases/{case['id']}/cancel", headers=auth(user.id))
    assert again.status_code == 409
    events = client.get(f"{base(project)}/cases/{case['id']}/events", headers=auth(user.id)).json()["items"]
    assert [e["to"] for e in events][-1] == "CANCELLED" and events[0]["to"] == "CREATED"


def test_repository_connection_rules(client, db, project, user, delivery):
    r = client.post(
        f"{base(project)}/repositories",
        headers=auth(user.id),
        json={"provider": "fake", "owner": "acme", "name": "missing-repo-xyz"},
    )
    assert r.status_code == 409 and r.json()["code"] == "repository_not_found"
    r = client.post(
        f"{base(project)}/repositories",
        headers=auth(user.id),
        json={"provider": "github", "owner": "acme", "name": "x", "credential_ref": "ghp_abcdefghijklmnop"},
    )
    assert r.status_code == 422 and r.json()["code"] == "token_not_allowed"


def test_capabilities_are_honest(client, project, user, delivery):
    caps = client.get(f"{base(project)}/capabilities", headers=auth(user.id)).json()
    assert caps["live_deployment_providers"] == [] and caps["force_push"] is False
    assert caps["build"]["wheels"] is False and caps["repository_providers"]["fake"]["live"] is False
