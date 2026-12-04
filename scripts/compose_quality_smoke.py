"""
Quality Guardian integration test against a running docker-compose.agent-smoke.yml stack (fake LLM provider,
FAKE sandbox backend, no keys). Exercises: archive import -> snapshot -> quality run -> plan approval bound to
the plan hash -> Boom worker process -> Assembly Sandbox jobs (fake runtime) -> static checks -> evidence ->
gate -> JSON/Markdown reports in the artifact registry.

The fake runtime never executes anything and produces no harness reports, so every execution check must end
WITHOUT a verdict and the gate must NOT pass: this is the "missing evidence is never a pass" property, end to
end. Real execution is covered by the `sandbox-real` CI job (gVisor).

    python scripts/compose_quality_smoke.py --base-url http://127.0.0.1:18000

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
FAKE_KEY = "AKIA" + "QUALITYSMOKE0000"  # a syntactically valid, fake access key id
REPO = {
    "app/__init__.py": "",
    "app/main.py": "def add(a, b):\n    return a + b\n",
    "app/settings.py": f"AWS_ACCESS_KEY_ID = '{FAKE_KEY}'\n",
    "tests/test_main.py": "from app.main import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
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
    c.user_id = c.json("POST", "/platform/users", {"email": f"qg{stamp}@example.com", "name": "QG"}, (201,))["id"]
    org = c.json("POST", "/platform/organizations", {"name": f"QG {stamp}"}, (201,))
    project = c.json("POST", f"/platform/organizations/{org['id']}/projects", {"name": "Quality"}, (201,))
    repo = f"/v1/projects/{project['id']}/repository"
    base = f"/v1/projects/{project['id']}/quality"

    caps = c.json("GET", f"{base}/capabilities")
    check(caps["sandbox_available"] and caps["runtime_profile"] == "fake", "capabilities report the fake runtime")
    check(caps["advisory_database"]["available"] is False, "no advisory database configured (reported, not hidden)")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in REPO.items():
            zf.writestr(path, content)
    status, raw = c.call("POST", f"{repo}/imports/archive", buf.getvalue(), "application/zip")
    check(status == 202, f"archive accepted ({status})")
    import_id = json.loads(raw)["id"]

    def imported():
        run = c.json("GET", f"{repo}/imports/{import_id}")
        return run if run["status"] in ("completed", "failed", "cancelled") else None

    snapshot_id = wait_for(imported, "import")["snapshot_id"]
    check(bool(snapshot_id), "immutable snapshot created")

    run = c.json("POST", f"{base}/runs", {"snapshot_id": snapshot_id, "profile": "standard"}, (202,))
    check(run["status"] == "queued" and len(run["revision_sha256"]) == 64, "quality run bound to an exact revision")

    def awaiting():
        r = c.json("GET", f"{base}/runs/{run['id']}")
        return r if r["status"] == "awaiting_approval" else None

    wait_for(awaiting, "plan approval gate")
    plan = c.json("GET", f"{base}/runs/{run['id']}/plan")
    check(plan["requires_approval"] and plan["executions"], "the execution plan needs an owner/admin approval")
    check(
        all(e["network"] == "none" and e["harness"]["source"] for e in plan["executions"]),
        "every planned job is network-denied and shows its harness source",
    )
    bad = c.call(
        "POST",
        f"{base}/runs/{run['id']}/approval",
        json.dumps({"decision": "approved", "plan_sha256": "0" * 64}).encode(),
    )[0]
    check(bad == 409, "approval of a different plan hash is refused")
    c.json("POST", f"{base}/runs/{run['id']}/approval", {"decision": "approved", "plan_sha256": plan["plan_sha256"]})

    def finished():
        r = c.json("GET", f"{base}/runs/{run['id']}")
        return (
            r
            if r["status"] in ("completed", "failed", "cancelled") and (r.get("resources") or {}).get("cleanup")
            else None
        )

    done = wait_for(finished, "quality run")
    check(done["status"] == "completed", f"verification completed in the worker ({done['status']})")
    checks = {x["check_id"]: x for x in c.json("GET", f"{base}/runs/{run['id']}/checks")["items"]}
    executed = [x for x in checks.values() if x["sandbox_job_id"]]
    check(len(executed) >= 4, f"{len(executed)} checks ran as Assembly Sandbox jobs")
    check(
        all(x["status"] not in ("passed", "failed") for x in executed),
        "the fake runtime produced no evidence, so no execution check claims a verdict",
    )
    check(checks["secrets"]["status"] == "completed", "static secret scan completed")
    secrets = c.json("GET", f"{base}/runs/{run['id']}/secrets")
    check(
        any(f["path"] == "app/settings.py" and f["line_start"] == 1 for f in secrets["findings"]),
        "secret finding located (file and line)",
    )
    status, findings_raw = c.call("GET", f"{base}/runs/{run['id']}/findings")
    check(status == 200 and FAKE_KEY.encode() not in findings_raw, "secret value redacted from findings")
    gate = c.json("GET", f"{base}/runs/{run['id']}/gate")["current"]
    check(
        gate["outcome"] in ("FAIL", "INCOMPLETE") and gate["outcome"] != "PASS",
        f"gate does not pass without evidence ({gate['outcome']})",
    )
    status, report = c.call("GET", f"{base}/runs/{run['id']}/report?format=json")
    check(status == 200 and json.loads(report)["gate"]["outcome"] == gate["outcome"], "JSON report stored")
    check(FAKE_KEY.encode() not in report, "secret value redacted from the report")
    status, md = c.call("GET", f"{base}/runs/{run['id']}/report?format=markdown")
    check(status == 200 and b"# Quality report" in md, "Markdown report stored")
    evidence = c.json("GET", f"{base}/runs/{run['id']}/evidence")["items"]
    report_art = next(e for e in evidence if e["kind"] == "report")
    status, content = c.call("GET", f"/v1/projects/{project['id']}/artifacts/{report_art['artifact_id']}/content")
    check(status == 200, "report artifact readable (hash verified by the registry)")
    rec = c.json("POST", f"{base}/reconcile")
    check(rec["woken"] == [], "reconcile finds nothing stalled")
    print("PASS: quality guardian compose integration")


if __name__ == "__main__":
    main()
