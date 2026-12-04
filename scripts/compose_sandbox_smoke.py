"""
Assembly Sandbox integration test against a running docker-compose.agent-smoke.yml stack (fake LLM provider,
FAKE sandbox backend, no keys). Exercises: archive import -> snapshot -> workspace -> execution request ->
approval bound to the spec hash -> Boom worker process -> fake isolated run -> artifact registry -> logs ->
cleanup -> reconciliation. The fake backend never starts a process; real isolation is covered by the
`sandbox-real` CI job (gVisor).

    python scripts/compose_sandbox_smoke.py --base-url http://127.0.0.1:18000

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
REPO = {"app/main.py": "print('hello')\n", "tests/test_app.py": "def test_ok():\n    assert True\n"}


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


def wait_for(fn, what: str, timeout: float = 240.0):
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
    c.user_id = c.json("POST", "/platform/users", {"email": f"sb{stamp}@example.com", "name": "SB"}, (201,))["id"]
    org = c.json("POST", "/platform/organizations", {"name": f"SB {stamp}"}, (201,))
    project = c.json("POST", f"/platform/organizations/{org['id']}/projects", {"name": "Sandbox"}, (201,))
    repo = f"/v1/projects/{project['id']}/repository"
    base = f"/v1/projects/{project['id']}/sandbox"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in REPO.items():
            zf.writestr(path, content)
    status, raw = c.call("POST", f"{repo}/imports/archive", buf.getvalue(), "application/zip")
    check(status == 202, f"archive accepted ({status})")
    run_id = json.loads(raw)["id"]

    def imported():
        run = c.json("GET", f"{repo}/imports/{run_id}")
        return run if run["status"] in ("completed", "failed", "cancelled") else None

    snapshot_id = wait_for(imported, "import")["snapshot_id"]
    check(bool(snapshot_id), "immutable snapshot created")

    ws = c.json("POST", f"{base}/workspaces", {"snapshot_id": snapshot_id}, (201,))
    check(ws["file_count"] == len(REPO) and ws["status"] == "active", "workspace materialized from the snapshot")

    job = c.json(
        "POST",
        f"{base}/executions",
        {
            "workspace_id": ws["id"],
            "workspace_revision": ws["revision_sha256"],
            "image": "python-3.12",
            "command": ["bs-fake", "copy", "app/main.py", "report/main.txt"],
            "purpose": "build",
            "outputs": [{"path": "report", "name": "report", "media_type": "text/plain", "max_bytes": 1000}],
        },
        (202,),
    )
    check(job["requires_approval"] and "initial_execution" in job["approval_reasons"], "execution needs approval")
    check(job["network"]["mode"] == "none", "network denied by default")

    def awaiting():
        j = c.json("GET", f"{base}/executions/{job['id']}")
        return j if j["status"] == "awaiting_approval" else None

    awaiting_job = wait_for(awaiting, "approval gate")
    bad = c.call(
        "POST",
        f"{base}/executions/{job['id']}/approval",
        json.dumps({"decision": "approved", "spec_sha256": "0" * 64}).encode(),
    )[0]
    check(bad == 409, "approval of a different operation hash is refused")
    c.json(
        "POST",
        f"{base}/executions/{job['id']}/approval",
        {"decision": "approved", "spec_sha256": awaiting_job["spec_sha256"]},
    )

    def finished():
        j = c.json("GET", f"{base}/executions/{job['id']}")
        done = j["status"] in ("completed", "failed", "cancelled", "expired") and j["cleanup_status"] != "pending"
        return j if done else None

    done = wait_for(finished, "sandbox execution")
    check(done["status"] == "completed" and done["exit_code"] == 0, f"executed in the worker ({done['status']})")
    check(done["cleanup_status"] == "done" and done["runtime_profile"] == "fake", "runtime resources cleaned up")
    arts = c.json("GET", f"{base}/executions/{job['id']}/artifacts")["items"]
    output = next((a for a in arts if a["artifact_type"] == "sandbox_output"), None)
    check(output is not None and output["metadata"]["path"] == "report/main.txt", "declared output collected")
    status, content = c.call("GET", f"/v1/projects/{project['id']}/artifacts/{output['id']}/content")
    check(status == 200 and content == REPO["app/main.py"].encode(), "artifact content matches (hash verified)")
    status, log = c.call("GET", f"{base}/executions/{job['id']}/logs?stream=stdout")
    check(status == 200, "bounded logs retrievable")

    rec = c.json("POST", f"{base}/reconcile", None, (202,))
    wait_for(
        lambda: c.json("GET", f"/v1/projects/{project['id']}/runs/{rec['run_id']}")["status"] == "completed",
        "reconciliation run",
    )
    check(True, "reconciliation completed")
    disallowed = c.call(
        "POST",
        f"{base}/executions",
        json.dumps(
            {
                "workspace_id": ws["id"],
                "workspace_revision": ws["revision_sha256"],
                "image": "python-3.12",
                "command": ["true"],
                "purpose": "run",
                "network": "allowlist",
            }
        ).encode(),
    )[0]
    check(disallowed == 422, "network allowlists are refused (not implemented)")
    print("PASS: assembly sandbox compose integration")


if __name__ == "__main__":
    main()
