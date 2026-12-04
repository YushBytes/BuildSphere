"""
Quality Guardian fixtures: snapshots via the Phase 5 ingestion, the fake sandbox backend with a harness
EMULATOR (scripted reports; nothing is executed), a synthetic advisory bundle and a Boom driver.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import select

from src.boom.engine import states
from src.boom.engine.models import Task, WorkflowRun
from src.boom.engine.worker import TaskWorker
from src.platform.database import get_session_factory
from src.quality import harness as harnesses
from src.sandbox.fake_backend import STATE
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401
from tests.sandbox.conftest import auth, make_snapshot, registry, sandbox_env, wired  # noqa: F401
from tests.workflow_support import Clock

PY_REPO = {
    "app/__init__.py": "",
    "app/main.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
    "tests/test_main.py": "import pytest\n\nfrom app.main import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "requirements.txt": "requests==2.31.0\n",
    "README.md": "# demo\n",
}


def junit(cases: list[tuple[str, str, str]]) -> bytes:
    """cases: (classname, name, outcome in passed|failed|error|skipped|collection)."""
    parts = []
    for cls, name, outcome in cases:
        inner = {
            "passed": "",
            "failed": '<failure message="assert 1 == 2">AssertionError: assert 1 == 2</failure>',
            "error": '<error message="boom">RuntimeError</error>',
            "skipped": '<skipped message="not today"/>',
            "collection": '<error message="collection failure">ImportError while importing test module</error>',
        }[outcome]
        cls_attr = "" if outcome == "collection" else cls
        parts.append(f'<testcase classname="{cls_attr}" name="{name}" time="0.01">{inner}</testcase>')
    return (
        f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{"".join(parts)}</testsuite></testsuites>'.encode()
    )


@dataclass
class HarnessEmulator:
    """Scripted harness results by harness id. Values: report dict, (report, extra files), 'hang', or callable."""

    scripts: dict[str, Any] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def defaults(self) -> dict[str, Any]:
        return {
            "build.python": {
                "status": "ran",
                "tool": {"name": "python-compile", "version": "3.12"},
                "verdict": "passed",
                "files": 3,
                "errors": [],
            },
            "tests.pytest": (
                {
                    "status": "ran",
                    "tool": {"name": "pytest", "version": "pytest 8"},
                    "exit_code": 0,
                    "junit": "junit.xml",
                },
                {"quality/junit.xml": junit([("tests.test_main", "test_add", "passed")])},
            ),
            "tests.unittest": {
                "status": "ran",
                "tool": {"name": "unittest"},
                "cases": [{"id": "tests.test_main.T.test_add", "outcome": "passed", "message": "", "duration_ms": 1}],
                "loader_errors": [],
            },
            "lint.ruff": {
                "status": "ran",
                "tool": {"name": "ruff", "version": "ruff 0.6"},
                "mode": "lint",
                "exit_code": 0,
                "report": [],
                "cwd": "/workspace/work",
            },
            "format.ruff": {
                "status": "ran",
                "tool": {"name": "ruff"},
                "mode": "format",
                "exit_code": 0,
                "output_tail": "3 files already formatted",
            },
            "typecheck.mypy": {"status": "ran", "tool": {"name": "mypy"}, "exit_code": 0, "output_tail": ""},
            "migrations.alembic": {
                "status": "ran",
                "tool": {"name": "alembic", "version": "1.14"},
                "database": {"engine": "sqlite", "version": "3.45", "disposable": True},
                "steps": [{"step": s, "ok": True} for s in ("upgrade_head", "downgrade_base", "upgrade_head_again")],
                "verdict": "passed",
                "drift": {"status": "no_drift"},
            },
        }

    def __call__(self, argv: list[str], inputs: dict[str, bytes]) -> Any:
        parsed = harnesses.parse_label(argv)
        if parsed is None:
            return None
        harness_id = parsed[0][len("bsq/") :].split("@")[0]
        self.calls.append(harness_id)
        item = self.scripts.get(harness_id, self.defaults().get(harness_id))
        if callable(item):
            item = item(parsed[1], inputs)
        if item in ("hang", "oom"):
            return item
        if item is None:
            return (b"", b"", 0, {})  # the harness wrote nothing: REPORT_MISSING
        report, extra = item if isinstance(item, tuple) else (item, {})
        return (b"harness ran\n", b"", 0, {"quality/report.json": json.dumps(report).encode(), **extra})


@pytest.fixture()
def emulator(wired):  # noqa: F811
    emu = HarnessEmulator()
    STATE.emulators.append(emu)
    yield emu


@pytest.fixture()
def advisory_db(tmp_path, sandbox_env):  # noqa: F811
    """A SYNTHETIC advisory bundle (test data only; ids are not real advisories)."""
    doc = {
        "schema": "buildsphere.advisory-bundle/1",
        "source": "synthetic test fixture",
        "version": "test-2026.12",
        "generated_at": "2026-12-01T00:00:00Z",
        "ecosystems": ["PyPI", "npm", "crates.io", "Go"],
        "advisories": [
            {
                "id": "BSQ-SYNTH-0001",
                "summary": "Synthetic advisory for tests",
                "database_specific": {"severity": "HIGH"},
                "affected": [
                    {
                        "package": {"ecosystem": "PyPI", "name": "requests"},
                        "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.32.0"}]}],
                    }
                ],
            },
            {
                "id": "BSQ-SYNTH-0002",
                "summary": "Synthetic npm advisory",
                "severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}],
                "affected": [
                    {
                        "package": {"ecosystem": "npm", "name": "left-pad"},
                        "ranges": [{"type": "SEMVER", "events": [{"introduced": "1.0.0"}, {"last_affected": "1.1.0"}]}],
                    }
                ],
            },
            {
                "id": "BSQ-SYNTH-0003",
                "summary": "Withdrawn",
                "withdrawn": "2026-01-01T00:00:00Z",
                "affected": [{"package": {"ecosystem": "PyPI", "name": "flask"}, "versions": ["2.0.0"]}],
            },
        ],
    }
    path = tmp_path / "advisories.json"
    path.write_text(json.dumps(doc))
    sandbox_env(QUALITY_ADVISORY_DB=str(path))
    return path


def drive(registry_obj: Any, run_id: str, *, max_cycles: int = 600) -> str:
    """Runs workers until the quality run is terminal or waiting for plan approval (child sandbox runs included)."""
    clock = Clock()
    worker = TaskWorker(registry_obj, get_session_factory(), worker_id="qg-test-worker", lease_seconds=300, clock=clock)
    for _ in range(max_cycles):
        s = get_session_factory()()
        try:
            status = s.get(WorkflowRun, run_id).status
            gate = s.execute(select(Task).where(Task.run_id == run_id, Task.key == "approval")).scalar_one()
        finally:
            s.close()
        if status in states.RUN_TERMINAL:
            return status
        if gate.status == states.WAITING_APPROVAL:
            return "awaiting_approval"
        if not worker.run_once():
            clock.advance(90)
    raise AssertionError("quality run did not settle")


def base(project_obj) -> str:
    return f"/v1/projects/{project_obj.id}/quality"
