"""
Cross-system integration fixtures (Phase 11).

`system` composes the REAL backend: one Boom registry with every workflow system registered (Intelligence,
planning, Agent Runtime, Project Intelligence, Assembly Sandbox, Quality Guardian, Recovery Engine, Delivery
Platform), the real API, the real workers and the real database (SQLite, or PostgreSQL when
BUILDSPHERE_TEST_DATABASE_URL is set). Only the edges are deterministic fakes, all refused in production:

- LLM: the scripted agent LLM (falls back to the scripted Intelligence LLM); no network, no key.
- Sandbox: the fake backend with an emulator of BuildSphere's OWN harnesses (no project code is executed).
- Delivery: deterministic fake repository/deployment providers; the dev_env secret provider.

Nothing here contacts GitHub, an LLM provider or a deployment platform.
"""

import os
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import Depends

import api as api_module
from src.intelligence.api import _service
from src.intelligence.service import IntelligenceService
from src.platform.api.deps import get_db
from src.sandbox.fake_backend import STATE, FakeBackend
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import build_registry
from tests.agents.conftest import ScriptedAgentLLM
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401
from tests.quality.conftest import HarnessEmulator
from tests.recovery.conftest import drive_all
from tests.sandbox.conftest import sandbox_env  # noqa: F401

API_KEY = os.environ["API_KEY"]


def auth(user_id: str, **extra: str) -> dict[str, str]:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id, **extra}


@pytest.fixture()
def system(client, sandbox_env):  # noqa: F811
    sandbox_env(DELIVERY_FAKE_PROVIDERS="true", DELIVERY_SECRET_PROVIDER="dev_env")
    llm = ScriptedAgentLLM()
    agents = build_agent_registry()
    registry = build_registry(provider_factory=lambda: llm, agent_registry=agents, sandbox_backend_factory=FakeBackend)
    emulator = HarnessEmulator()
    STATE.emulators.append(emulator)  # after build_registry, which installs the patch and build emulators

    def _intelligence(db=Depends(get_db)):  # noqa: B008, F811 — the request's session, not the fixture
        return IntelligenceService(db, llm_factory=lambda: llm)

    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = registry, agents
    api_module.app.dependency_overrides[_service] = _intelligence
    yield SimpleNamespace(
        llm=llm, registry=registry, emulator=emulator, drive=lambda run_id: drive_all(registry, run_id)
    )
    api_module.app.dependency_overrides.pop(_service, None)
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def ok(response: Any, *statuses: int) -> Any:
    """Asserts the status (default 2xx) and returns the JSON body."""
    expected = statuses or (200, 201, 202)
    assert response.status_code in expected, (
        f"{response.request.method} {response.request.url}: {response.status_code} {response.text[:400]}"
    )
    return response.json() if response.content else None
