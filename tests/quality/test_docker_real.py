"""
Quality Guardian against a REAL container runtime (opt-in: BUILDSPHERE_SANDBOX_REAL=1).

API -> Boom -> Assembly Sandbox (docker backend; hardened = gVisor runsc in CI, standard = runc locally) ->
harnesses -> parsed evidence -> gate -> report. The base image is the digest-pinned default; the tool-image
scenario runs only when BUILDSPHERE_QUALITY_TOOL_IMAGE names a digest-pinned image built from
docker/quality-tools/Dockerfile (CI builds and pushes it to a local registry first).
"""

import json
import os

import pytest
from sqlalchemy import select

from src.config import DEFAULT_SANDBOX_IMAGES
from src.sandbox.models import SandboxJob

from .conftest import auth, base, drive, make_snapshot

pytestmark = pytest.mark.skipif(
    os.environ.get("BUILDSPHERE_SANDBOX_REAL") != "1",
    reason="real-runtime probes are opt-in (BUILDSPHERE_SANDBOX_REAL=1)",
)
PROFILE = os.environ.get("BUILDSPHERE_SANDBOX_PROFILE", "standard")
TOOL_IMAGE = os.environ.get("BUILDSPHERE_QUALITY_TOOL_IMAGE", "")


@pytest.fixture()
def real(client, sandbox_env):
    import api as api_module
    from src.workflows.agents import build_agent_registry
    from src.workflows.definitions import build_registry

    images = {"python-3.12": DEFAULT_SANDBOX_IMAGES["python-3.12"]}
    if TOOL_IMAGE:
        images["python-quality-3.12"] = TOOL_IMAGE
    sandbox_env(
        SANDBOX_BACKEND="docker",
        SANDBOX_ISOLATION=PROFILE,
        SANDBOX_OCI_RUNTIME="runsc" if PROFILE == "hardened" else "runc",
        SANDBOX_IMAGES=json.dumps(images),
        QUALITY_TOOL_IMAGE="python-quality-3.12" if TOOL_IMAGE else "python-3.12",
    )
    original = api_module.app.state.boom_registry
    api_module.app.state.boom_registry = build_registry(agent_registry=build_agent_registry())
    yield api_module.app.state.boom_registry
    api_module.app.state.boom_registry = original


def _verify(client, reg, project, user, snapshot_id, profile):
    r = client.post(
        f"{base(project)}/runs", json={"snapshot_id": snapshot_id, "profile": profile}, headers=auth(user.id)
    )
    assert r.status_code == 202, r.text
    run = r.json()
    assert drive(reg, run["run_id"]) == "awaiting_approval"
    plan = client.get(f"{base(project)}/runs/{run['id']}/plan", headers=auth(user.id)).json()
    a = client.post(
        f"{base(project)}/runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
    )
    assert a.status_code == 200, a.text
    assert drive(reg, run["run_id"], max_cycles=2000) == "completed"
    checks = {
        c["check_id"]: c
        for c in client.get(f"{base(project)}/runs/{run['id']}/checks", headers=auth(user.id)).json()["items"]
    }
    gate = client.get(f"{base(project)}/runs/{run['id']}/gate", headers=auth(user.id)).json()["current"]
    return run, checks, gate


def _summary(checks: dict) -> str:
    """Compact, untruncated diagnostics for CI logs: each check's status, reason, summary and job outcome."""
    out = {}
    for cid, c in sorted(checks.items()):
        sandbox = (c.get("details") or {}).get("sandbox") or {}
        out[cid] = {
            "status": c["status"],
            "reason": c.get("reason_code"),
            "summary": (c.get("summary") or "")[:300],
            "job": {k: sandbox.get(k) for k in ("job_status", "job_failure_code", "exit_code", "runtime_profile")},
            "tails": {k: str((c.get("details") or {}).get(k) or "")[-600:] for k in ("output_tail", "stderr_tail")},
        }
    return json.dumps(out, indent=1)


CLEAN = {
    "calc.py": "def add(a, b):\n    return a + b\n",
    "test_calc.py": "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n"
    "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n"
    "    @unittest.skip('demo')\n    def test_skipped(self):\n        pass\n",
}
BROKEN = {
    "calc.py": "def add(a, b):\n    return a - b\n",
    "broken.py": "def oops(:\n    pass\n",
    "test_calc.py": "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n"
    "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
}


def test_real_build_and_unittest_in_the_base_image(client, real, db, project, user):
    snap = make_snapshot(db, project, CLEAN)
    run, checks, gate = _verify(client, real, project, user, snap.id, "quick")
    assert checks["build"]["status"] == "passed", checks["build"]
    assert checks["build"]["metrics"]["files_compiled"] == 2
    tests = checks["tests"]
    assert tests["status"] == "passed", tests
    assert (tests["metrics"]["passed"], tests["metrics"]["skipped"]) == (1, 1)
    assert tests["details"]["sandbox"]["runtime_profile"] == PROFILE
    if not TOOL_IMAGE:  # ruff is not in the base image: reported, never passed
        assert checks["lint"]["status"] == "not_supported" and checks["lint"]["reason_code"] == "TOOL_UNAVAILABLE"
        assert gate["outcome"] == "INCOMPLETE"
    jobs = db.execute(select(SandboxJob).where(SandboxJob.project_id == project.id)).scalars().all()
    assert jobs and all(
        j.backend == "docker" and j.runtime_profile == PROFILE and j.cleanup_status == "done" for j in jobs
    )
    assert all(j.spec["network"]["mode"] == "none" for j in jobs)


def test_real_build_and_test_failures_are_reported_with_evidence(client, real, db, project, user):
    snap = make_snapshot(db, project, BROKEN)
    run, checks, gate = _verify(client, real, project, user, snap.id, "quick")
    assert checks["build"]["status"] == "failed"
    finding = client.get(f"{base(project)}/runs/{run['id']}/findings?check_id=build", headers=auth(user.id)).json()[
        "items"
    ][0]
    assert (finding["path"], finding["line_start"]) == ("broken.py", 1)
    assert checks["tests"]["status"] == "failed" and checks["tests"]["metrics"]["failed"] == 1
    assert gate["outcome"] == "FAIL"


TOOLS = {
    "app/__init__.py": "",
    "app/core.py": "import os\n\n\ndef total(values: list[int]) -> int:\n    return sum(values)\n\n\n"
    "def broken() -> int:\n    return 'not an int'\n",
    "tests/test_core.py": "import pytest\n\nfrom app.core import total\n\n\ndef test_total():\n"
    "    assert total([1, 2]) == 3\n\n\ndef test_fails():\n    assert total([1]) == 2\n",
    "alembic.ini": "[alembic]\nscript_location = migrations\n",
    "migrations/env.py": """from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config


def run():
    section = config.get_section(config.config_ini_section)
    engine = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run()
""",
    "migrations/script.py.mako": "",
    "migrations/versions/a1_init.py": """import sqlalchemy as sa
from alembic import op

revision = "a1"
down_revision = None


def upgrade():
    op.create_table("t", sa.Column("id", sa.Integer, primary_key=True))


def downgrade():
    op.drop_table("t")
""",
}


@pytest.mark.skipif(not TOOL_IMAGE, reason="needs BUILDSPHERE_QUALITY_TOOL_IMAGE (digest-pinned tool image)")
def test_real_pytest_ruff_mypy_and_disposable_migrations_in_the_tool_image(client, real, db, project, user):
    snap = make_snapshot(db, project, TOOLS)
    run, checks, gate = _verify(client, real, project, user, snap.id, "comprehensive")
    summary = _summary(checks)
    expected = {"tests": "failed", "lint": "failed", "typecheck": "failed", "migrations_runtime": "passed"}
    assert {k: checks[k]["status"] for k in expected} == expected, summary
    tests = checks["tests"]
    assert (tests["metrics"]["passed"], tests["metrics"]["failed"]) == (1, 1), summary
    assert checks["lint"]["status"] == "failed"  # F401 unused import os
    lint = client.get(f"{base(project)}/runs/{run['id']}/findings?check_id=lint", headers=auth(user.id)).json()
    assert any(f["rule"] == "ruff.F401" and f["path"] == "app/core.py" and f["line_start"] == 1 for f in lint["items"])
    assert checks["typecheck"]["status"] == "failed", checks["typecheck"]
    mypy = client.get(f"{base(project)}/runs/{run['id']}/findings?check_id=typecheck", headers=auth(user.id)).json()
    assert any(f["path"] == "app/core.py" and f["line_start"] == 9 for f in mypy["items"])
    mig = checks["migrations_runtime"]
    assert mig["status"] == "passed", mig
    assert mig["details"]["database"]["engine"] == "sqlite" and mig["details"]["database"]["disposable"] is True
    assert gate["outcome"] == "FAIL"
