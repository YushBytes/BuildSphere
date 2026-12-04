"""
Recovery Engine against a REAL container runtime (opt-in: BUILDSPHERE_SANDBOX_REAL=1; hardened = gVisor in CI).

The patch harness, the quality harnesses and all project code run in real sandbox containers. The model is the
deterministic fake provider (no live LLM). With BUILDSPHERE_QUALITY_TOOL_IMAGE (digest-pinned image built from
docker/quality-tools) the full deterministic loop runs on real ruff evidence and must end VERIFIED.
"""

import json
import os

import pytest
from sqlalchemy import select

from src.config import DEFAULT_SANDBOX_IMAGES
from src.sandbox.models import SandboxJob, SandboxWorkspace
from tests.agents.conftest import ScriptedAgentLLM, call, final

from .conftest import CORE, approve_current, auth, base, drive_all, findings, get_case, make_snapshot, qbase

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
    llm = ScriptedAgentLLM()
    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    agents = build_agent_registry()
    api_module.app.state.agent_registry = agents
    api_module.app.state.boom_registry = build_registry(provider_factory=lambda: llm, agent_registry=agents)
    yield {"registry": api_module.app.state.boom_registry, "llm": llm}
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def _quality(client, reg, project, user, snapshot_id):
    from tests.quality.conftest import drive

    r = client.post(
        f"{qbase(project)}/runs", json={"snapshot_id": snapshot_id, "profile": "quick"}, headers=auth(user.id)
    )
    run = r.json()
    assert drive(reg, run["run_id"]) == "awaiting_approval"
    plan = client.get(f"{qbase(project)}/runs/{run['id']}/plan", headers=auth(user.id)).json()
    client.post(
        f"{qbase(project)}/runs/{run['id']}/approval",
        headers=auth(user.id),
        json={"decision": "approved", "plan_sha256": plan["plan_sha256"]},
    )
    assert drive(reg, run["run_id"], max_cycles=2000) == "completed"
    return client.get(f"{qbase(project)}/runs/{run['id']}", headers=auth(user.id)).json()


def _repair(client, reg, project, user, case):
    r = client.post(f"{base(project)}/cases/from-quality", headers=auth(user.id), json=case)
    assert r.status_code == 202, r.text
    c = r.json()
    drive_all(reg, c["analysis_run_id"], max_cycles=3000)
    c = get_case(client, project, user, c["id"])
    assert c["state"] == "PROPOSAL_READY", c
    assert approve_current(client, project, user, c).status_code == 200
    s = client.post(f"{base(project)}/cases/{c['id']}/start", headers=auth(user.id))
    drive_all(reg, s.json()["attempt"]["run_id"], max_cycles=4000)
    return get_case(client, project, user, c["id"])


@pytest.mark.skipif(not TOOL_IMAGE, reason="needs BUILDSPHERE_QUALITY_TOOL_IMAGE (digest-pinned tool image)")
def test_real_unused_import_repair_is_applied_and_verified(client, real, db, project, user):
    repo = {
        "app/__init__.py": "",
        "app/core.py": CORE,
        "tests/test_core.py": "from app.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    }
    snap = make_snapshot(db, project, repo)
    q = _quality(client, real["registry"], project, user, snap.id)
    lint = findings(client, project, user, q["id"], check_id="lint")
    assert [(f["rule"], f["path"], f["line_start"]) for f in lint] == [("ruff.F401", "app/core.py", 1)], lint
    case = _repair(client, real["registry"], project, user, {"quality_run_id": q["id"], "finding_ids": [lint[0]["id"]]})
    assert case["state"] == "VERIFIED" and case["outcome"] == "VERIFIED", case
    job = db.execute(select(SandboxJob).where(SandboxJob.approval_source.like("recovery:%"))).scalar_one()
    assert job.backend == "docker" and job.runtime_profile == PROFILE and job.cleanup_status == "done"
    assert job.spec["network"]["mode"] == "none"
    v = client.get(f"{base(project)}/cases/{case['id']}/verification", headers=auth(user.id)).json()
    assert v["targets"][0]["result"] == "resolved" and v["gate"]["outcome"] == "PASS"
    assert db.get(SandboxWorkspace, case["base_workspace_id"]).revision_sha256 == case["base_revision_sha256"]


def test_real_syntax_error_repair_in_the_base_image(client, real, db, project, user):
    repo = {"calc.py": "def add(a, b):\n    return a + b\n", "broken.py": "def oops(:\n    pass\n"}
    snap = make_snapshot(db, project, repo)
    q = _quality(client, real["registry"], project, user, snap.id)
    build = findings(client, project, user, q["id"], check_id="build")
    assert [(f["rule"], f["path"], f["line_start"]) for f in build] == [("build.syntax_error", "broken.py", 1)]
    fix = [
        {
            "path": "broken.py",
            "op": "modify",
            "reason": "close the parameter list",
            "hunks": [{"start_line": 1, "old_lines": ["def oops(:"], "new_lines": ["def oops():"]}],
        }
    ]
    real["llm"].scripts["repair_planner"] = [
        call("recovery.read_file", path="broken.py"),
        final(summary="fix syntax", edits=fix, expected_outcome="compiles"),
    ]
    case = _repair(
        client, real["registry"], project, user, {"quality_run_id": q["id"], "finding_ids": [build[0]["id"]]}
    )
    cmp = client.get(f"{base(project)}/cases/{case['id']}/comparison", headers=auth(user.id)).json()
    assert cmp["targets"] == [{"finding_id": build[0]["id"], "result": "resolved"}], cmp
    if TOOL_IMAGE:
        assert case["outcome"] == "VERIFIED", case
    else:  # ruff (format, lint) is not in the base image: the gate is INCOMPLETE, so never VERIFIED
        assert case["outcome"] == "INCOMPLETE_VERIFICATION" and case["state"] == "NEEDS_HUMAN_REVIEW", case
