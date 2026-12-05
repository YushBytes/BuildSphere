"""
Delivery Platform builds against a REAL container runtime (opt-in: BUILDSPHERE_SANDBOX_REAL=1; hardened = gVisor
in CI). The build harness runs in a real sandbox container (network none). Repository and deployment providers stay
the deterministic fakes (no live GitHub, no live deployment). With BUILDSPHERE_QUALITY_TOOL_IMAGE the whole chain
(real Quality Guardian gate -> change set -> commit -> push -> real sandbox build -> verified artifact) runs.
"""

import hashlib
import json
import os

import pytest

from src.config import DEFAULT_SANDBOX_IMAGES
from src.delivery import build as builds
from src.platform.artifacts import service as artifacts
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import SandboxJob

from .conftest import REPO, approve_changeset, auth, base, drive_all, make_snapshot, open_case, released, setup_delivery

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
    from tests.agents.conftest import ScriptedAgentLLM

    images = {"python-3.12": DEFAULT_SANDBOX_IMAGES["python-3.12"]}
    if TOOL_IMAGE:
        images["python-quality-3.12"] = TOOL_IMAGE
    sandbox_env(
        SANDBOX_BACKEND="docker",
        SANDBOX_ISOLATION=PROFILE,
        SANDBOX_OCI_RUNTIME="runsc" if PROFILE == "hardened" else "runc",
        SANDBOX_IMAGES=json.dumps(images),
        QUALITY_TOOL_IMAGE="python-quality-3.12" if TOOL_IMAGE else "python-3.12",
        DELIVERY_FAKE_PROVIDERS="true",
    )
    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    agents = build_agent_registry()
    api_module.app.state.agent_registry = agents
    api_module.app.state.boom_registry = build_registry(
        provider_factory=lambda: ScriptedAgentLLM(), agent_registry=agents
    )
    yield api_module.app.state.boom_registry
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def test_build_harness_in_a_real_sandbox(real, db, project, user):
    from src.workflows.sandbox import create_execution

    files = {**REPO, "scripts/run.sh": "#!/bin/sh\necho hi\n"}
    snap = make_snapshot(db, project, files)
    db.commit()
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    db.commit()
    plan = builds.plan({"wall_clock_seconds": 300}, "python-3.12", DEFAULT_SANDBOX_IMAGES["python-3.12"])
    req = sandbox.ExecutionRequest(
        workspace_id=ws.id,
        workspace_revision=ws.revision_sha256,
        image="python-3.12",
        command=tuple(builds.command()),
        purpose="build",
        outputs=tuple(plan["outputs"]),
        limits=tuple(sorted(plan["limits"].items())),
        network="none",
    )
    job, _ = create_execution(
        db,
        real,
        project_id=project.id,
        organization_id=project.organization_id,
        req=req,
        actor_id=user.id,
        idempotency_key=f"real-build:{ws.id}",
        approval_source="test:real-build",
    )
    db.commit()
    drive_all(real, job.run_id, max_cycles=3000)
    db.expire_all()
    job = db.get(SandboxJob, job.id)
    assert job.status == "completed" and job.exit_code == 0, (job.status, job.failure_code)
    assert job.spec["network"]["mode"] == "none"
    outputs = {}
    for aid in job.output_artifact_ids:
        row = artifacts.get_for_project(db, project.id, aid)
        outputs[row.metadata_json["path"]] = artifacts.read(db, row).data
    report = json.loads(outputs["build/report.json"])
    assert report["ok"] is True and report["python"].startswith("3.12"), report
    archive = outputs[builds.ARCHIVE]
    assert hashlib.sha256(archive).hexdigest() == report["artifact"]["sha256"]
    members = builds.read_archive(archive)
    revision = {f.path: f.sha256 for f in workspaces.files_of(db, db.get(type(ws), ws.id))}
    assert {p: hashlib.sha256(d).hexdigest() for p, d in members.items()} == revision
    assert "scripts/run.sh" in members


@pytest.mark.skipif(not TOOL_IMAGE, reason="needs BUILDSPHERE_QUALITY_TOOL_IMAGE for a real PASS gate")
def test_verified_revision_is_delivered_and_built_for_real(real, client, db, project, user):
    ctx = setup_delivery(client, db, project, user)
    assert ctx["quality"]["gate_outcome"] == "PASS", ctx["quality"]
    case = open_case(
        client, project, user, {"quality_run_id": ctx["quality"]["id"], "repository_id": ctx["repo"]["id"]}
    )
    assert case["state"] == "AWAITING_APPROVAL", case
    pushed = approve_changeset(client, project, user, case)
    assert pushed["state"] == "PUSHED", pushed
    rel = released(client, project, user, pushed)
    assert rel["state"] == "ready", rel
    prov = client.get(f"{base(project)}/releases/{rel['id']}/provenance", headers=auth(user.id)).json()
    assert prov["builder"]["runtime_profile"] == PROFILE and prov["builder"]["network"] == "none"
    assert prov["verification"]["archive_members_match_revision"] is True
