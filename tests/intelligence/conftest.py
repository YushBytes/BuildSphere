import pytest

# Reuse the platform's disposable-database fixtures (db is dropped/recreated per test).
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401

from src.intelligence.contracts.v1 import IdeaInput
from src.intelligence.service import IntelligenceService

from .fixtures import IDEA, ScriptedLLM


@pytest.fixture()
def llm():
    return ScriptedLLM()


@pytest.fixture()
def service(db, llm):  # noqa: F811
    return IntelligenceService(db, llm_factory=lambda: llm)


@pytest.fixture()
def idea_project(service, project, user):  # noqa: F811
    service.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    return project


@pytest.fixture()
def settings_env(monkeypatch):
    from src import config as config_module

    def _apply(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        config_module.get_settings.cache_clear()

    yield _apply
    config_module.get_settings.cache_clear()
