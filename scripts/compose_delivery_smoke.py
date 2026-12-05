"""
Delivery Platform integration test against a running docker-compose.agent-smoke.yml stack (fake LLM provider,
FAKE sandbox backend, DETERMINISTIC FAKE repository/deployment providers; no keys, no live GitHub, no live
deployment).

Recovery Engine repair (fake runtime) -> its Quality Guardian verification revision -> delivery case. The fake
runtime produces no execution evidence, so the gate is not PASS and delivery is REJECTED (fail closed). Only an
explicit, audited admin waiver under a policy that allows waivers lets it continue: reviewable change set ->
approval bound to the change-set hash -> fake delivery branch + commit (verified) -> release -> sandbox build
(fake runtime, BuildSphere's own harness algorithm) -> verified artifact + provenance -> fake deployment -> health
-> report that labels every fake integration as not live.

    python scripts/compose_delivery_smoke.py --base-url http://127.0.0.1:18000

Uses only the standard library.
"""

import argparse
import io
import json
import time
import zipfile

from compose_recovery_smoke import REPO, Client, check, wait_for


def repaired_revision(c: Client, pid: str) -> tuple[str, str]:
    """Snapshot -> quality -> recovery repair; returns (snapshot id, verification quality run id)."""
    repo, qb, rb = f"/v1/projects/{pid}/repository", f"/v1/projects/{pid}/quality", f"/v1/projects/{pid}/recovery"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in REPO.items():
            zf.writestr(path, content)
    status, raw = c.call("POST", f"{repo}/imports/archive", buf.getvalue(), "application/zip")
    check(status == 202, f"archive accepted ({status})")
    import_id = json.loads(raw)["id"]
    snapshot_id = wait_for(
        lambda: (lambda r: r if r["status"] in ("completed", "failed") else None)(
            c.json("GET", f"{repo}/imports/{import_id}")
        ),
        "import",
    )["snapshot_id"]
    run = c.json("POST", f"{qb}/runs", {"snapshot_id": snapshot_id, "profile": "quick"}, (202,))
    wait_for(lambda: c.json("GET", f"{qb}/runs/{run['id']}")["status"] == "awaiting_approval", "plan approval")
    plan = c.json("GET", f"{qb}/runs/{run['id']}/plan")
    c.json("POST", f"{qb}/runs/{run['id']}/approval", {"decision": "approved", "plan_sha256": plan["plan_sha256"]})
    wait_for(lambda: c.json("GET", f"{qb}/runs/{run['id']}")["status"] == "completed", "quality run")
    sast = c.json("GET", f"{qb}/runs/{run['id']}/findings?check_id=sast")["items"]
    target = next(f for f in sast if f["rule"] == "sast.dynamic_execution")
    case = c.json(
        "POST", f"{rb}/cases/from-quality", {"quality_run_id": run["id"], "finding_ids": [target["id"]]}, (202,)
    )
    ready = wait_for(
        lambda: (lambda x: x if x["state"] not in ("CREATED", "ANALYZING", "DIAGNOSED") else None)(
            c.json("GET", f"{rb}/cases/{case['id']}")
        ),
        "analysis",
    )
    proposal = c.json("GET", f"{rb}/cases/{case['id']}/proposals/{ready['current_proposal_id']}")
    c.json("POST", f"{rb}/cases/{case['id']}/proposals/{proposal['id']}/request-approval")
    c.json(
        "POST",
        f"{rb}/cases/{case['id']}/proposals/{proposal['id']}/approval",
        {"decision": "approved", "proposal_sha256": proposal["proposal_sha256"], "acknowledge_high_risk": True},
    )
    c.json("POST", f"{rb}/cases/{case['id']}/start", None, (202,))
    wait_for(
        lambda: (
            c.json("GET", f"{rb}/cases/{case['id']}")["state"]
            in ("VERIFIED", "FAILED", "NEEDS_HUMAN_REVIEW", "ROLLED_BACK")
        ),
        "repair and verification",
        400,
    )
    v = c.json("GET", f"{rb}/cases/{case['id']}/verification")
    check(bool(v["verification_quality_run_id"]), "repaired revision verified by an independent quality run")
    return snapshot_id, v["verification_quality_run_id"]


def settle(c: Client, path: str, done: tuple[str, ...], what: str, key: str = "state") -> dict:
    return wait_for(lambda: (lambda x: x if x[key] in done else None)(c.json("GET", path)), what, 300)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    c = Client(parser.parse_args().base_url)
    wait_for(lambda: c.call("GET", "/health")[0] == 200, "API health")
    stamp = int(time.time() * 1000)
    c.user_id = c.json("POST", "/platform/users", {"email": f"dl{stamp}@example.com", "name": "DL"}, (201,))["id"]
    org = c.json("POST", "/platform/organizations", {"name": f"DL {stamp}"}, (201,))
    pid = c.json("POST", f"/platform/organizations/{org['id']}/projects", {"name": "Delivery"}, (201,))["id"]
    c.json(
        "PUT",
        f"/platform/organizations/{org['id']}/budgets",
        {"scope_type": "organization", "period": "month", "limit_requests": 50},
    )
    db = f"/v1/projects/{pid}/delivery"
    caps = c.json("GET", f"{db}/capabilities")
    check(caps["live_deployment_providers"] == [] and caps["force_push"] is False, "capabilities are honest")

    snapshot_id, verification_run = repaired_revision(c, pid)
    repo = c.json(
        "POST",
        f"{db}/repositories",
        {"provider": "fake", "owner": "acme", "name": f"svc-{stamp}", "seed_snapshot_id": snapshot_id},
        (201,),
    )
    check(repo["default_branch"] == "main", "fake repository connected (not a live repository)")
    c.json(
        "PUT",
        f"{db}/policies",
        {
            "document": {
                "allowed_repositories": [repo["full_name"]],
                "required_quality_profile": "quick",
                "allow_gate_waiver": True,
                "allowed_targets": ["fake-dev"],
                "allowed_environments": ["dev", "production"],
            }
        },
        (201,),
    )

    blocked = c.json("POST", f"{db}/cases", {"quality_run_id": verification_run, "repository_id": repo["id"]}, (202,))
    blocked = settle(c, f"{db}/cases/{blocked['id']}", ("REJECTED", "AWAITING_APPROVAL", "FAILED"), "validation")
    check(
        blocked["state"] == "REJECTED" and blocked["failure_code"] == "QUALITY_GATE_NOT_PASSED",
        "a gate without execution evidence blocks delivery (fail closed)",
    )

    case = c.json(
        "POST",
        f"{db}/cases",
        {
            "quality_run_id": verification_run,
            "repository_id": repo["id"],
            "gate_waiver_reason": "compose smoke: the fake runtime cannot produce execution evidence",
        },
        (202,),
    )
    case = settle(
        c,
        f"{db}/cases/{case['id']}",
        ("AWAITING_APPROVAL", "REJECTED", "FAILED", "NEEDS_HUMAN_REVIEW"),
        "validation with waiver",
    )
    check(case["state"] == "AWAITING_APPROVAL" and case["waiver"]["used"], "audited waiver applied; awaiting approval")
    cs = c.json("GET", f"{db}/cases/{case['id']}/changeset")
    check(
        cs["verified"] and [f["path"] for f in cs["files"]] == ["app/calc.py"], "reviewable, hash-verified change set"
    )
    check("-    return eval(expr)" in cs["diffs"]["app/calc.py"], "diff shows the repair")
    c.json(
        "POST",
        f"{db}/cases/{case['id']}/approval",
        {"decision": "approved", "changeset_sha256": case["changeset_sha256"]},
    )
    case = settle(c, f"{db}/cases/{case['id']}", ("PUSHED", "FAILED", "NEEDS_HUMAN_REVIEW"), "commit and push")
    check(
        case["state"] == "PUSHED" and case["branch"].startswith("buildsphere/delivery-"),
        f"delivery branch {case['branch']} at verified commit {str(case['commit_sha'])[:12]}",
    )

    rel = c.json("POST", f"{db}/cases/{case['id']}/releases", {}, (202,))
    rel = settle(c, f"{db}/releases/{rel['id']}", ("ready", "failed"), "sandbox build")
    check(rel["state"] == "ready" and bool(rel["artifact_sha256"]), f"artifact {rel['artifact_sha256'][:12]} verified")
    prov = c.json("GET", f"{db}/releases/{rel['id']}/provenance")
    check(prov["verification"]["archive_members_match_revision"], "provenance: archive matches the revision")

    target = c.json("POST", f"{db}/targets", {"name": "fake-dev", "provider": "fake"}, (201,))
    dev = c.json(
        "POST",
        f"{db}/environments",
        {
            "name": "dev",
            "kind": "development",
            "target_id": target["id"],
            "requires_approval": False,
            "deployers": "members",
        },
        (201,),
    )
    prod = c.json(
        "POST", f"{db}/environments", {"name": "production", "kind": "production", "target_id": target["id"]}, (201,)
    )
    status, _ = c.call(
        "POST",
        f"{db}/cases/{case['id']}/deployments",
        json.dumps({"release_id": rel["id"], "environment_id": prod["id"]}).encode(),
    )
    check(status == 409, "production refuses an unapproved release")
    d = c.json(
        "POST", f"{db}/cases/{case['id']}/deployments", {"release_id": rel["id"], "environment_id": dev["id"]}, (202,)
    )
    d = settle(c, f"{db}/deployments/{d['id']}", ("succeeded", "failed", "needs_review", "rolled_back"), "deployment")
    check(d["state"] == "succeeded" and d["health"]["status"] == "PASS", "fake deployment verified healthy")

    report = c.json("GET", f"{db}/cases/{case['id']}/report")
    check(any("NOT a live" in i for i in report["integrations"]), "report labels fake integrations as not live")
    check(
        report["chain"]["waiver"]["used"] and report["chain"]["repository"]["commit_sha"] == case["commit_sha"],
        "report preserves the chain (waiver, commit, artifact, deployment)",
    )
    status, md = c.call("GET", f"{db}/cases/{case['id']}/report?format=markdown&kind=deployment")
    check(status == 200 and b"## Deployments" in md, "deployment report stored")
    print("PASS: delivery platform compose integration")


if __name__ == "__main__":
    main()
