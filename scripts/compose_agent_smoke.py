"""
Agent Runtime integration test against a running docker-compose.agent-smoke.yml
stack (fake LLM provider). Exercises: API -> Boom (PostgreSQL) -> worker process
-> Agent Runtime -> fake provider -> usage ledger -> artifact registry.

    python scripts/compose_agent_smoke.py --base-url http://127.0.0.1:18000

Exits non-zero on the first failed check. Uses only the standard library.
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request

API_KEY = "smoke-test-api-key"


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.user_id: str | None = None

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
        headers = {"X-API-Key": API_KEY, "Content-Type": "application/json"}
        if self.user_id:
            headers["X-User-Id"] = self.user_id
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            return 0, b""  # not reachable (yet): callers polling /health retry

    def json(self, method: str, path: str, body: dict | None = None, expect: tuple[int, ...] = (200,)) -> dict:
        status, raw = self.call(method, path, body)
        check(status in expect, f"{method} {path} -> {status}" + ("" if status in expect else f" {raw[:300]!r}"))
        return json.loads(raw)


def check(condition: bool, message: str) -> None:
    if not condition:
        print(f"FAIL: {message}")
        sys.exit(1)
    print(f"ok   {message}")


def wait_for(fn, what: str, timeout: float = 120.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(1)
    check(False, f"timed out waiting for {what}")


def finished(c: Client, base: str, execution_id: str) -> dict:
    def poll():
        r = c.json("GET", f"{base}/agent-executions/{execution_id}")
        return r if r["status"] in ("failed", "succeeded", "cancelled") else None

    return wait_for(poll, f"execution {execution_id} to finish")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    c = Client(parser.parse_args().base_url)

    wait_for(lambda: c.call("GET", "/health")[0] == 200, "API health", timeout=180.0)
    user = c.json(
        "POST", "/platform/users", {"email": f"smoke{int(time.time())}@example.com", "name": "Smoke"}, expect=(201,)
    )
    c.user_id = user["id"]
    org = c.json("POST", "/platform/organizations", {"name": f"Smoke {int(time.time())}"}, expect=(201,))
    project = c.json("POST", f"/platform/organizations/{org['id']}/projects", {"name": "FitSlot"}, expect=(201,))
    base = f"/v1/projects/{project['id']}"
    body = {"agent_id": "requirements_analyst", "input": {"requirements_text": "Members book classes and pay."}}

    agents = c.json("GET", "/v1/agents")
    check(
        {a["agent_id"] for a in agents["items"]}
        >= {"requirements_analyst", "architecture_analyst", "engineering_planner"},
        "built-in agents are registered",
    )

    # 1. Fail closed: enforce policy and no budget -> the worker refuses the provider call.
    first = c.json("POST", f"{base}/agent-executions", body, expect=(202,))
    failed = finished(c, base, first["execution_id"])
    check(
        failed["status"] == "failed" and failed["error_code"] == "NO_BUDGET_CONFIGURED",
        f"no budget -> refused before any provider call ({failed['error_code']})",
    )
    check(failed["usage"]["requests"] == 0, "nothing was metered for the refused execution")

    # 2. With a budget, the worker process runs the agent end to end.
    c.json(
        "PUT",
        f"/platform/organizations/{org['id']}/budgets",
        {"scope_type": "organization", "period": "month", "limit_requests": 50},
    )
    second = c.json("POST", f"{base}/agent-executions", body, expect=(202,))
    done = finished(c, base, second["execution_id"])
    check(done["status"] == "succeeded", f"execution succeeded in the worker container ({done.get('error_code')})")
    check(done["output"]["missing_information"][0]["topic"] == "Refunds", "structured output validated and stored")
    check([a["tool"] for a in done["actions"]] == ["project.get_metadata@1", None], "tool call then final answer")
    check(done["usage"]["requests"] == 2 and done["usage"]["tokens"] > 0, "each model step metered in the ledger")

    actions = c.json("GET", f"{base}/agent-executions/{second['execution_id']}/actions")["items"]
    check(
        actions[0]["result"]["name"] == "FitSlot" and actions[0]["status"] == "executed",
        "tool result is project-scoped and recorded",
    )

    artifact_id = done["artifact_ids"][0]
    meta = c.json("GET", f"{base}/artifacts/{artifact_id}")
    status, raw = c.call("GET", f"{base}/artifacts/{artifact_id}/content")
    check(status == 200 and hashlib.sha256(raw).hexdigest() == meta["sha256"], "result artifact hash verifies")

    status, stream = c.call("GET", f"/v1/projects/{project['id']}/runs/{done['run_id']}/events")
    text = stream.decode()
    ids = [int(line[4:]) for line in text.splitlines() if line.startswith("id: ")]
    check(
        status == 200 and "AGENT_COMPLETED" in text and ids[:-1] == list(range(1, len(ids))),
        "ordered, gapless run events include AGENT_COMPLETED",
    )

    usage = c.json("GET", f"{base}/usage")
    check(usage["summary"]["total"]["requests"] == 2, "project usage shows exactly the two metered attempts")
    print("PASS: agent runtime compose integration")


if __name__ == "__main__":
    main()
