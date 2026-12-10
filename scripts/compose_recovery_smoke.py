"""
Recovery Engine integration test against a running docker-compose.agent-smoke.yml stack (fake LLM provider,
FAKE sandbox backend, no keys).

Quality Guardian finds a static security indicator (eval) -> recovery case -> deterministic classification ->
Root-Cause Analyst hypothesis (fake provider, metered) -> Repair Planner proposal -> validation and risk (HIGH) ->
approval bound to the proposal hash with an explicit high-risk acknowledgement -> patch applied by BuildSphere's
harness in the (fake) sandbox -> new revision -> delegated Quality Guardian verification -> comparison -> outcome
-> report -> rollback.

The fake runtime produces no execution evidence, so the outcome must NOT be VERIFIED: missing evidence is never a
pass. Real execution is covered by the `sandbox-real` CI job (gVisor).

    python scripts/compose_recovery_smoke.py --base-url http://127.0.0.1:18000

Uses only the standard library.
"""

import argparse
import io
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile

API_KEY = "smoke-test-api-key"
REPO = {
    "app/__init__.py": "",
    "app/calc.py": "def evaluate(expr):\n    return eval(expr)\n",
    "tests/test_calc.py": "from app.calc import evaluate\n\n\ndef test_evaluate():\n    assert evaluate('2') == 2\n",
}


def check(condition: bool, message: str) -> None:
    if not condition:
        print(f"FAIL: {message}")
        sys.exit(1)
    print(f"ok   {message}")


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.user_id: str | None = None

    def call(
        self, method: str, path: str, body: bytes | None = None, content_type: str = "application/json"
    ) -> tuple[int, bytes]:
        headers = {"X-API-Key": API_KEY, "Content-Type": content_type}
        if self.user_id:
            headers["X-User-Id"] = self.user_id
        req = urllib.request.Request(self.base + path, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            return 0, b""

    def json(self, method: str, path: str, body: dict | None = None, expect: tuple[int, ...] = (200,)) -> dict:
        status, raw = self.call(method, path, json.dumps(body).encode() if body is not None else None)
        check(status in expect, f"{method} {path} -> {status}" + ("" if status in expect else f" {raw[:300]!r}"))
        return json.loads(raw)


def wait_for(fn, what: str, timeout: float = 300.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(1)
    check(False, f"timed out waiting for {what}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    c = Client(parser.parse_args().base_url)
    wait_for(lambda: c.call("GET", "/health")[0] == 200, "API health")
    stamp = int(time.time() * 1000)
    c.user_id = c.json("POST", "/platform/users", {"email": f"re{stamp}@example.com", "name": "RE"}, (201,))["id"]
    org = c.json("POST", "/platform/organizations", {"name": f"RE {stamp}"}, (201,))
    project = c.json("POST", f"/platform/organizations/{org['id']}/projects", {"name": "Recovery"}, (201,))
    pid = project["id"]
    # LLM_BUDGET_POLICY=enforce: without a budget every provider call is refused (fail closed).
    c.json(
        "PUT",
        f"/platform/organizations/{org['id']}/budgets",
        {"scope_type": "organization", "period": "month", "limit_requests": 50},
    )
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
    target = next((f for f in sast if f["rule"] == "sast.dynamic_execution"), None)
    check(target is not None and target["path"] == "app/calc.py", "Quality Guardian found the eval() indicator")

    case = c.json(
        "POST", f"{rb}/cases/from-quality", {"quality_run_id": run["id"], "finding_ids": [target["id"]]}, (202,)
    )
    ready = wait_for(
        lambda: (lambda x: x if x["state"] not in ("CREATED", "ANALYZING", "DIAGNOSED") else None)(
            c.json("GET", f"{rb}/cases/{case['id']}")
        ),
        "analysis",
    )
    check(ready["state"] == "PROPOSAL_READY", f"proposal ready ({ready['state']} {ready.get('failure_code')})")
    check(ready["classification"]["category"] == "SECURITY_FINDING", "classified from evidence")
    check(
        ready["diagnosis"]["hypotheses"] and ready["diagnosis"]["hypotheses"][0]["basis"] == "hypothesis",
        "AI root cause recorded as a hypothesis",
    )
    pid_ = ready["current_proposal_id"]
    proposal = c.json("GET", f"{rb}/cases/{case['id']}/proposals/{pid_}")
    check(proposal["risk"] == "HIGH" and proposal["hash_valid"], "proposal validated, risk HIGH, hash valid")
    check("-    return eval(expr)" in proposal["diffs"]["app/calc.py"], "reviewable diff")
    c.json("POST", f"{rb}/cases/{case['id']}/proposals/{pid_}/request-approval")
    bad = c.call(
        "POST",
        f"{rb}/cases/{case['id']}/proposals/{pid_}/approval",
        json.dumps({"decision": "approved", "proposal_sha256": proposal["proposal_sha256"]}).encode(),
    )[0]
    check(bad == 422, "high-risk approval without acknowledgement refused")
    c.json(
        "POST",
        f"{rb}/cases/{case['id']}/proposals/{pid_}/approval",
        {"decision": "approved", "proposal_sha256": proposal["proposal_sha256"], "acknowledge_high_risk": True},
    )
    c.json("POST", f"{rb}/cases/{case['id']}/start", None, (202,))
    done = wait_for(
        lambda: (lambda x: x if x["state"] in ("VERIFIED", "FAILED", "NEEDS_HUMAN_REVIEW", "ROLLED_BACK") else None)(
            c.json("GET", f"{rb}/cases/{case['id']}")
        ),
        "repair and verification",
        400,
    )
    files = c.json("GET", f"{rb}/cases/{case['id']}/files")
    check(
        files["applied"] and files["repaired_revision_sha256"] != files["base_revision_sha256"],
        "patch applied in the sandbox as a new revision",
    )
    v = c.json("GET", f"{rb}/cases/{case['id']}/verification")
    check(bool(v["verification_quality_run_id"]), "independent Quality Guardian verification ran")
    check(done["outcome"] != "VERIFIED", f"no execution evidence, so not VERIFIED ({done['outcome']})")
    check(v["targets"][0]["result"] == "resolved", "the targeted static finding is resolved")
    # The case outcome is committed before the separate report task writes its artifact.
    report_path = f"{rb}/cases/{case['id']}/report?format=markdown&kind=repair"

    def report_when_ready():
        status, body = c.call("GET", report_path)
        return None if status == 404 else (status, body)

    status, md = wait_for(report_when_ready, "repair report publication", 30)
    check(status == 200 and b"AI-generated hypotheses" in md, "recovery report stored")
    rb_ = c.json("POST", f"{rb}/cases/{case['id']}/rollback", {"reason": "smoke test rollback of an unverified repair"})
    check(rb_["state"] == "ROLLED_BACK" and rb_["rollback"]["verified"], "rollback restored the base revision")
    print("PASS: recovery engine compose integration")


if __name__ == "__main__":
    main()
