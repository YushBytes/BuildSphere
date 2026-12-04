"""Assembly Sandbox fixtures: snapshots via the Phase 5 ingestion code, a fake-backend Boom registry, settings."""

import os

import pytest

import api as api_module
from src import config as config_module
from src.project_intel import service as pi_service
from src.project_intel.models import RepositorySnapshot, SnapshotFile
from src.sandbox.fake_backend import STATE, FakeBackend
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import build_registry
from tests.agents.conftest import ScriptedAgentLLM
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401

API_KEY = os.environ["API_KEY"]
REPO = {
    "app/main.py": "print('hello from the sandbox')\n",
    "tests/test_app.py": "def test_ok():\n    assert True\n",
    "README.md": "# demo\n",
}


def auth(user_id, **extra):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id, **extra}


def make_snapshot(session, proj, files=None) -> RepositorySnapshot:
    """An immutable snapshot built with the real Phase 5 ingestion (blob store + manifest)."""
    blobs = pi_service.BlobStore(proj.organization_id, proj.id)
    entries = [(p, c.encode(), len(c.encode())) for p, c in sorted((files or REPO).items())]
    result = pi_service.ingest(entries, blobs, pi_service.Limits.from_settings())
    snap = RepositorySnapshot(
        organization_id=proj.organization_id,
        project_id=proj.id,
        source_type="archive",
        manifest_sha256=pi_service.manifest_sha256(result.files),
        file_count=len(result.files),
        total_bytes=result.total_bytes,
        languages={},
        skipped={},
        status="ready",
    )
    session.add(snap)
    session.flush()
    for f in result.files:
        session.add(
            SnapshotFile(
                snapshot_id=snap.id,
                path=f["path"],
                sha256=f["sha256"],
                size_bytes=f["size_bytes"],
                language=f["language"],
                category=f["category"],
                line_count=f["line_count"],
                content_status=f["content_status"],
            )
        )
    session.commit()
    return snap


@pytest.fixture()
def sandbox_env(monkeypatch):
    def _set(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, str(v))
        config_module.get_settings.cache_clear()

    _set(SANDBOX_BACKEND="fake")
    STATE.reset()
    yield _set
    config_module.get_settings.cache_clear()
    STATE.reset()


@pytest.fixture()
def wired(client, sandbox_env):  # noqa: F811
    llm = ScriptedAgentLLM()
    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    agents = build_agent_registry()
    api_module.app.state.agent_registry = agents
    api_module.app.state.boom_registry = build_registry(
        provider_factory=lambda: llm, agent_registry=agents, sandbox_backend_factory=lambda: FakeBackend()
    )
    yield {"llm": llm}
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def registry():
    return api_module.app.state.boom_registry
