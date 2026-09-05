import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_TEST_WORKSPACE = Path(tempfile.mkdtemp(prefix="launchpad-test-workspace-"))
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="launchpad-test-db-"))

os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("API_KEY", "test-api-key")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("WORKSPACE_ROOT", str(_TEST_WORKSPACE))
# SQLite, not Postgres: this is the disposable unit-test database, not the
# platform database — see tests/platform/conftest.py and README for the
# distinction, and tests/platform/test_postgres_integration.py for the
# real-Postgres tests this environment can't run.
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TEST_DB_DIR / 'platform_test.db'}")

from src.llm.base import LLMClient


class FakeLLMClient(LLMClient):
    """
    A scripted LLMClient for tests. Queue up canned responses with
    `queue()`, or use `generate_fn` for dynamic behavior based on the prompt.
    """

    def __init__(self, responses=None, generate_fn=None):
        self._responses = list(responses or [])
        self._generate_fn = generate_fn
        self.prompts_seen = []

    def generate(self, prompt: str) -> str:
        self.prompts_seen.append(prompt)
        if self._generate_fn:
            return self._generate_fn(prompt)
        if not self._responses:
            raise AssertionError("FakeLLMClient ran out of queued responses")
        return self._responses.pop(0)


@pytest.fixture
def fake_llm():
    return FakeLLMClient()


@pytest.fixture
def llm_factory():
    def _make(responses=None, generate_fn=None):
        return FakeLLMClient(responses=responses, generate_fn=generate_fn)
    return _make


@pytest.fixture
def workspace_root():
    from src.config import get_settings
    return get_settings().workspace_root


@pytest.fixture
def valid_manifest_json():
    return """{
  "business_type": "gym",
  "business_name": "IronWorks",
  "plugins": ["google_auth", "class_scheduler"],
  "db_tables": [],
  "ui_components": [],
  "api_routes": [],
  "env_vars": []
}"""
