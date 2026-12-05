"""
Multi-tenant isolation and authorization across every system (Phase 11).

Two organizations. Organization B gets real resources in every system (brief run, import, snapshot, analysis,
quality run, recovery case and proposal, sandbox workspace and job, delivery repository, case, target, environment,
agent execution, artifacts). Then, from organization A:

1. every project-scoped route in the live OpenAPI schema is called with organization B's project id;
2. every route is called on A's own project with B's resource ids substituted (cross-tenant ID substitution);
3. an organization-B member (not admin) attempts every admin decision;
4. identities are forged or missing.

The backend must refuse every one; nothing may return a 2xx, and B's state must be unchanged. The frontend is not
involved: these are direct API requests, which is what an attacker would send.
"""

import json
import re
import uuid

import pytest

import api as api_module
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as orgs
from src.platform.repositories import projects as projects_repo
from src.platform.repositories import users as users_repo
from tests.agents.conftest import call, final
from tests.intelligence.fixtures import IDEA
from tests.project_intel.fixtures import make_zip
from tests.recovery.conftest import LINT_REPO, lint_from_files

from .conftest import API_KEY, auth, ok

OPENAPI = api_module.app.openapi()


@pytest.fixture()
def tenants(client, system, db, project, user, other_user):
    """Organization A: `user` (owner) with `project`. Organization B: `other_user` (owner) with a populated project."""
    org_b = orgs.create(db, name="Beta Corp", slug=f"beta-{uuid.uuid4().hex[:6]}")
    orgs.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    member_b = users_repo.create(db, email=f"member-{uuid.uuid4().hex[:6]}@example.com", name="Member B")
    orgs.add_member(db, organization_id=org_b.id, user_id=member_b.id, role=MembershipRole.MEMBER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="Beta", slug="beta", description=None)
    db.commit()
    hb, p = auth(other_user.id), f"/v1/projects/{project_b.id}"
    system.emulator.scripts["lint.ruff"] = lint_from_files()
    ids: dict[str, str] = {"project_id": project_b.id, "organization_id": org_b.id}

    ok(client.put(f"{p}/intelligence/idea", json=IDEA, headers=hb), 201)
    brief = ok(client.post(f"{p}/intelligence/brief-runs", headers=hb), 202)
    system.drive(brief["id"])
    ids["brief_run_id"] = brief["id"]
    imp = ok(
        client.post(
            f"{p}/repository/imports/archive",
            content=make_zip(LINT_REPO),
            headers=auth(other_user.id, **{"Content-Type": "application/zip"}),
        ),
        202,
    )
    system.drive(imp["id"])
    imp = ok(client.get(f"{p}/repository/imports/{imp['id']}", headers=hb))
    ids.update(import_run_id=imp["id"], snapshot_id=imp["snapshot_id"], analysis_id=imp["analysis_id"])
    graph = ok(client.get(f"{p}/repository/analyses/{imp['analysis_id']}/graph", headers=hb))
    ids["node_id"] = graph["nodes"][0]["id"]
    q = ok(
        client.post(f"{p}/quality/runs", json={"snapshot_id": imp["snapshot_id"], "profile": "quick"}, headers=hb), 202
    )
    system.drive(q["run_id"])
    plan = ok(client.get(f"{p}/quality/runs/{q['id']}/plan", headers=hb))
    ok(
        client.post(
            f"{p}/quality/runs/{q['id']}/approval",
            json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
            headers=hb,
        )
    )
    system.drive(q["run_id"])
    ids.update(quality_run_id=q["id"], quality_boom_run_id=q["run_id"])
    finding = ok(client.get(f"{p}/quality/runs/{q['id']}/findings", headers=hb))["items"][0]
    ids["fingerprint"] = finding["fingerprint"]
    rc = ok(
        client.post(
            f"{p}/recovery/cases/from-quality",
            json={"quality_run_id": q["id"], "finding_ids": [finding["id"]]},
            headers=hb,
        ),
        202,
    )
    system.drive(rc["analysis_run_id"])
    rc = ok(client.get(f"{p}/recovery/cases/{rc['id']}", headers=hb))
    ids.update(recovery_case_id=rc["id"], proposal_id=rc["current_proposal_id"])
    ok(client.post(f"{p}/recovery/cases/{rc['id']}/proposals/{rc['current_proposal_id']}/request-approval", headers=hb))
    ws = ok(client.post(f"{p}/sandbox/workspaces", json={"snapshot_id": imp["snapshot_id"]}, headers=hb), 201)
    ids["workspace_id"] = ws["id"]
    job = ok(
        client.post(
            f"{p}/sandbox/executions",
            headers=hb,
            json={
                "workspace_id": ws["id"],
                "workspace_revision": ws["revision_sha256"],
                "image": "python-3.12",
                "command": ["python", "-c", "print(1)"],
                "purpose": "run",
            },
        ),
        202,
    )
    system.drive(job["run_id"])
    ids.update(job_id=job["id"])
    repo = ok(
        client.post(
            f"{p}/delivery/repositories",
            headers=hb,
            json={
                "provider": "fake",
                "owner": "beta",
                "name": f"svc-{uuid.uuid4().hex[:8]}",
                "seed_snapshot_id": imp["snapshot_id"],
            },
        ),
        201,
    )
    ids["repository_id"] = repo["id"]
    ok(
        client.put(
            f"{p}/delivery/policies",
            headers=hb,
            json={"document": {"allowed_repositories": [repo["full_name"]], "required_quality_profile": "quick"}},
        ),
        201,
    )
    dcase = ok(
        client.post(f"{p}/delivery/cases", headers=hb, json={"quality_run_id": q["id"], "repository_id": repo["id"]}),
        202,
    )
    system.drive(dcase["validation_run_id"])
    ids["delivery_case_id"] = dcase["id"]
    target = ok(client.post(f"{p}/delivery/targets", json={"name": "beta-target", "provider": "fake"}, headers=hb), 201)
    env = ok(
        client.post(
            f"{p}/delivery/environments",
            headers=hb,
            json={"name": "dev", "kind": "development", "target_id": target["id"], "requires_approval": False},
        ),
        201,
    )
    ids.update(target_id=target["id"], environment_id=env["id"])
    secret = ok(
        client.post(
            f"{p}/delivery/secret-refs",
            headers=hb,
            json={
                "name": "API_TOKEN",
                "environment_id": env["id"],
                "provider": "dev_env",
                "locator": "env:BUILDSPHERE_DEV_SECRET_X",
            },
        ),
        201,
    )
    ids["ref_id"] = secret["id"]
    system.llm.scripts["release_analyst"] = [
        call("delivery.get_case"),
        final(summary="Nothing to deliver.", recommendation="insufficient_evidence"),
    ]
    ex = ok(
        client.post(
            f"{p}/agent-executions", headers=hb, json={"agent_id": "release_analyst", "input": {"case_id": dcase["id"]}}
        ),
        202,
    )
    system.drive(ex["run_id"])
    ids.update(execution_id=ex["execution_id"], agent_run_id=ex["run_id"])
    ids["artifact_id"] = ok(client.get(f"{p}/artifacts", headers=hb))["items"][0]["id"]
    run = ok(client.get(f"{p}/runs/{q['run_id']}", headers=hb))
    ids["task_id"] = run["tasks"][0]["id"]
    return {"b": ids, "member_b": member_b, "owner_b": other_user, "project_b": project_b}


def _value(param: str, path: str, ids: dict[str, str]) -> str:
    """The organization-B id that fits this path parameter."""
    if param == "project_id":
        return ids["project_id"]
    if param == "case_id":
        return ids["delivery_case_id"] if "/delivery/" in path else ids["recovery_case_id"]
    if param == "run_id":
        if "/quality/" in path:
            return ids["quality_run_id"]
        if "/repository/imports/" in path:
            return ids["import_run_id"]
        if "/brief-runs/" in path:
            return ids["brief_run_id"]
        return ids["quality_boom_run_id"]
    simple = {
        "snapshot_id",
        "analysis_id",
        "node_id",
        "job_id",
        "workspace_id",
        "execution_id",
        "artifact_id",
        "proposal_id",
        "repository_id",
        "fingerprint",
        "task_id",
        "ref_id",
        "organization_id",
    }
    if param in simple:
        return ids[param]
    if param == "kind":
        return "architecture" if "/reports/" in path else "requirements"
    if param == "approval_id":
        return str(uuid.uuid4())  # agent approval ids: none pending in B; an unknown id must still be refused
    if param in ("version",):
        return "1"
    if param == "name":
        return "overview"
    return str(uuid.uuid4())


def _project_routes() -> list[tuple[str, str]]:
    routes = []
    for path, ops in OPENAPI["paths"].items():
        if "{project_id}" not in path:
            continue
        for method in ops:
            routes.append((method.upper(), path))
    return sorted(routes)


def _fill(path: str, ids: dict[str, str], project_id: str) -> str:
    def sub(m: re.Match[str]) -> str:
        name = m.group(1)
        return project_id if name == "project_id" else _value(name, path, ids)

    return re.sub(r"\{([a-z_]+)\}", sub, path)


REFUSED = {401, 403, 404, 405, 409, 422}


def test_every_project_route_refuses_another_organization(client, tenants, project, user):
    ids = tenants["b"]
    routes = _project_routes()
    assert len(routes) > 120  # the whole API surface, not a hand-picked sample
    leaks = []
    for method, path in routes:
        url = _fill(path, ids, ids["project_id"])
        r = client.request(method, url, headers=auth(user.id), content=b"{}" if method != "GET" else None)
        if r.status_code not in REFUSED:
            leaks.append(f"{method} {path} -> {r.status_code}")
    assert leaks == []


def test_foreign_resource_ids_are_refused_inside_your_own_project(client, tenants, project, user):
    """Cross-tenant ID substitution: A's project in the URL, B's resource ids everywhere else."""
    ids = tenants["b"]
    leaks = []
    for method, path in _project_routes():
        params = set(re.findall(r"\{([a-z_]+)\}", path)) - {"project_id", "kind", "version", "name"}
        if not params:
            continue  # no foreign resource id to substitute (project-only routes are covered above)
        url = _fill(path, ids, project.id)
        r = client.request(method, url, headers=auth(user.id), content=b"{}" if method != "GET" else None)
        if r.status_code not in REFUSED:
            leaks.append(f"{method} {path} -> {r.status_code}")
    assert leaks == []


def test_organization_routes_and_audit_logs_are_isolated(client, tenants, user):
    org_b = tenants["b"]["organization_id"]
    for path in (
        f"/platform/organizations/{org_b}",
        f"/platform/organizations/{org_b}/members",
        f"/platform/organizations/{org_b}/projects",
        f"/platform/organizations/{org_b}/audit-logs",
        f"/platform/organizations/{org_b}/budgets",
        f"/platform/projects/{tenants['b']['project_id']}",
        f"/platform/projects/{tenants['b']['project_id']}/audit-logs",
    ):
        assert client.get(path, headers=auth(user.id)).status_code in (403, 404), path
    mine = ok(client.get("/platform/organizations", headers=auth(user.id)))
    assert org_b not in {m["organization"]["id"] for m in mine}


def test_members_cannot_take_admin_decisions(client, tenants):
    """
    An organization-B member (not owner/admin) is refused every admin decision on B's real pending items.
    (Cancelling quality runs, sandbox jobs, imports and recovery cases is member-level by design: it stops work and
    invalidates pending approvals, granting nothing; delivery cancellation is admin-only.)
    """
    ids, member = tenants["b"], tenants["member_b"]
    p, hm = f"/v1/projects/{ids['project_id']}", auth(member.id)
    attempts = {
        "recovery proposal approval": (
            "POST",
            f"{p}/recovery/cases/{ids['recovery_case_id']}/proposals/{ids['proposal_id']}/approval",
            {"decision": "approved", "proposal_sha256": "0" * 64},
        ),
        "delivery case cancel": ("POST", f"{p}/delivery/cases/{ids['delivery_case_id']}/cancel", {"reason": "x"}),
        "repository connection": (
            "POST",
            f"{p}/delivery/repositories",
            {"provider": "fake", "owner": "x", "name": "y"},
        ),
        "delivery policy": ("PUT", f"{p}/delivery/policies", {"document": {}}),
        "target registration": ("POST", f"{p}/delivery/targets", {"name": "t2", "provider": "fake"}),
        "secret reference": (
            "POST",
            f"{p}/delivery/secret-refs",
            {
                "name": "X",
                "environment_id": ids["environment_id"],
                "provider": "dev_env",
                "locator": "env:BUILDSPHERE_DEV_SECRET_X",
            },
        ),
        "sandbox approval": (
            "POST",
            f"{p}/sandbox/executions/{ids['job_id']}/approval",
            {"decision": "approved", "spec_sha256": "0" * 64},
        ),
        "quality plan approval": (
            "POST",
            f"{p}/quality/runs/{ids['quality_run_id']}/approval",
            {"decision": "approved", "plan_sha256": "0" * 64},
        ),
        "quality waiver": (
            "PUT",
            f"{p}/quality/findings/{ids['fingerprint']}/suppression",
            {"status": "accepted_risk", "reason": "member waiver attempt"},
        ),
        "project archive": ("POST", f"/platform/projects/{ids['project_id']}/archive", None),
    }
    for label, (method, url, body) in attempts.items():
        r = client.request(method, url, headers=hm, json=body)
        assert r.status_code == 403, f"{label}: {r.status_code} {r.text[:200]}"
    # B's state is unchanged by the refused attempts.
    owner = auth(tenants["owner_b"].id)
    assert (
        ok(client.get(f"{p}/recovery/cases/{ids['recovery_case_id']}", headers=owner))["state"] == "AWAITING_APPROVAL"
    )
    assert ok(client.get(f"{p}/delivery/cases/{ids['delivery_case_id']}", headers=owner))["state"] != "CANCELLED"


def test_forged_and_missing_identities_are_refused(client, tenants, project):
    url = f"/v1/projects/{project.id}/runs"
    assert client.get(url).status_code == 401  # no API key
    assert client.get(url, headers={"X-API-Key": "wrong", "X-User-Id": tenants["owner_b"].id}).status_code == 401
    assert client.get(url, headers={"X-API-Key": API_KEY}).status_code == 401  # no identity
    assert client.get(url, headers={"X-API-Key": API_KEY, "X-User-Id": str(uuid.uuid4())}).status_code == 401  # unknown
    assert client.get(url, headers={"X-API-Key": API_KEY, "X-User-Id": "' OR 1=1 --"}).status_code == 401
    # A real user of another organization is authenticated but not authorized.
    assert client.get(url, headers=auth(tenants["owner_b"].id)).status_code in (403, 404)


def test_errors_do_not_leak_internals(client, tenants, project, user, monkeypatch):
    from fastapi.testclient import TestClient

    from src.workflows import delivery as dw

    def boom(*args, **kwargs):
        raise RuntimeError("secret-internal-detail /srv/app/config.py password=hunter2")

    monkeypatch.setattr(dw, "effective_policy", boom)
    with TestClient(api_module.app, raise_server_exceptions=False) as raw:
        r = raw.get(f"/v1/projects/{project.id}/delivery/policies", headers=auth(user.id))
    assert r.status_code == 500
    assert "secret-internal-detail" not in r.text and "hunter2" not in r.text and "Traceback" not in r.text
    # Domain errors carry codes and plain messages, never stack traces or credentials.
    token = "ghp_" + "x" * 36  # token-shaped, built at runtime (not a credential)
    bad = client.post(
        f"/v1/projects/{project.id}/delivery/repositories",
        headers=auth(user.id),
        json={"provider": "github", "owner": "acme", "name": "x", "credential_ref": token},
    )
    assert bad.status_code == 422 and token not in json.dumps(bad.json())
