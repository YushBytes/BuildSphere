"""
Recovery Engine fixtures: Quality Guardian runs with the harness emulator (scripted results that depend on the
input files, so a repaired revision really changes the evidence), a Boom driver for multi-run flows, and
helpers for the API. Nothing executes project code: the fake runtime emulates BuildSphere's own harnesses.
"""

import json
from typing import Any

from src.boom.engine import states
from src.boom.engine.models import WorkflowRun
from src.boom.engine.worker import TaskWorker
from src.platform.database import get_session_factory
from tests.quality.conftest import (  # noqa: F401
    HarnessEmulator,
    advisory_db,
    auth,
    client,
    db,
    emulator,
    junit,
    make_snapshot,
    organization,
    other_user,
    project,
    registry,
    sandbox_env,
    user,
    wired,
)
from tests.workflow_support import Clock

CORE = "import os\nimport sys\n\n\ndef add(a, b):\n    return a + b\n\n\ndef argv():\n    return sys.argv\n"
LINT_REPO = {
    "app/__init__.py": "",
    "app/core.py": CORE,
    "tests/test_core.py": "from app.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "README.md": "# demo\n",
}


def lint_from_files(path: str = "app/core.py", needle: str = "import os"):
    """ruff emulation driven by the INPUT files: F401 while `import os` is present (exactly what ruff would say)."""

    def run(params: dict[str, Any], inputs: dict[str, bytes]):
        text = inputs.get(path, b"").decode()
        lines = text.split("\n")
        report = []
        if needle in lines:
            report = [
                {
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "filename": f"/workspace/work/{path}",
                    "location": {"row": lines.index(needle) + 1, "column": 8},
                    "end_location": {"row": lines.index(needle) + 1, "column": 10},
                }
            ]
        return {
            "status": "ran",
            "tool": {"name": "ruff", "version": "ruff 0.6"},
            "mode": "lint",
            "exit_code": 1 if report else 0,
            "report": report,
            "cwd": "/workspace/work",
        }

    return run


def emulate_pytest(path: str, bad: str):
    """pytest emulation: the test fails while `bad` is in `path`."""

    def run(params: dict[str, Any], inputs: dict[str, bytes]):
        failing = bad in inputs.get(path, b"").decode()
        return (
            {"status": "ran", "tool": {"name": "pytest"}, "exit_code": 1 if failing else 0, "junit": "junit.xml"},
            {"quality/junit.xml": junit([("tests.test_calc", "test_add", "failed" if failing else "passed")])},
        )

    return run


def drive_all(registry_obj: Any, run_id: str, *, max_cycles: int = 1500) -> str:
    """Runs workers until the run is terminal (children included); returns the run status."""
    clock = Clock()
    worker = TaskWorker(registry_obj, get_session_factory(), worker_id="re-test-worker", lease_seconds=300, clock=clock)
    idle = 0
    for _ in range(max_cycles):
        s = get_session_factory()()
        try:
            status = s.get(WorkflowRun, run_id).status
        finally:
            s.close()
        if status in states.RUN_TERMINAL:
            return status
        if worker.run_once():
            idle = 0
        else:
            idle += 1
            clock.advance(90)
            if idle > 40:
                return status
    raise AssertionError("run did not settle")


def base(project_obj) -> str:
    return f"/v1/projects/{project_obj.id}/recovery"


def qbase(project_obj) -> str:
    return f"/v1/projects/{project_obj.id}/quality"


def quality_run(client, project, user, snapshot_id: str, profile: str = "quick") -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    from tests.quality.conftest import drive

    r = client.post(
        f"{qbase(project)}/runs", json={"snapshot_id": snapshot_id, "profile": profile}, headers=auth(user.id)
    )
    assert r.status_code == 202, r.text
    run = r.json()
    if drive(registry(), run["run_id"]) == "awaiting_approval":
        plan = client.get(f"{qbase(project)}/runs/{run['id']}/plan", headers=auth(user.id)).json()
        a = client.post(
            f"{qbase(project)}/runs/{run['id']}/approval",
            headers=auth(user.id),
            json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
        )
        assert a.status_code == 200, a.text
        drive(registry(), run["run_id"])
    return client.get(f"{qbase(project)}/runs/{run['id']}", headers=auth(user.id)).json()


def findings(client, project, user, run_id: str, **filters) -> list[dict[str, Any]]:  # noqa: F811 — explicit parameters, not fixtures
    q = "&".join(f"{k}={v}" for k, v in filters.items())
    r = client.get(f"{qbase(project)}/runs/{run_id}/findings?{q}", headers=auth(user.id))
    assert r.status_code == 200, r.text
    return r.json()["items"]


def get_case(client, project, user, case_id: str) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.get(f"{base(project)}/cases/{case_id}", headers=auth(user.id))
    assert r.status_code == 200, r.text
    return r.json()


def open_case(client, project, user, body: dict[str, Any], *, manual: bool = False) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(f"{base(project)}/cases" + ("" if manual else "/from-quality"), json=body, headers=auth(user.id))
    assert r.status_code == 202, r.text
    case = r.json()
    drive_all(registry(), case["analysis_run_id"])
    return get_case(client, project, user, case["id"])


def approve_current(client, project, user, case: dict[str, Any], **extra) -> Any:  # noqa: F811 — explicit parameters, not fixtures
    pid = case["current_proposal_id"]
    p = client.get(f"{base(project)}/cases/{case['id']}/proposals/{pid}", headers=auth(user.id)).json()
    if case["state"] == "PROPOSAL_READY":
        r = client.post(f"{base(project)}/cases/{case['id']}/proposals/{pid}/request-approval", headers=auth(user.id))
        assert r.status_code == 200, r.text
    return client.post(
        f"{base(project)}/cases/{case['id']}/proposals/{pid}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "proposal_sha256": p["proposal_sha256"], **extra},
    )


def start_and_finish(client, project, user, case_id: str) -> dict[str, Any]:  # noqa: F811 — explicit parameters, not fixtures
    r = client.post(f"{base(project)}/cases/{case_id}/start", headers=auth(user.id))
    assert r.status_code == 202, r.text
    drive_all(registry(), r.json()["attempt"]["run_id"])
    return get_case(client, project, user, case_id)


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)
