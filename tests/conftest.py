import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_TEST_WORKSPACE = Path(tempfile.mkdtemp(prefix="launchpad-test-workspace-"))
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="launchpad-test-db-"))

# These are FORCED, not defaulted: the test suite must never inherit a real
# LLM key (live, billed calls), a real workspace (file writes), or a real
# database from the developer's shell or .env (load_dotenv() never
# overrides variables that are already set).
os.environ["GEMINI_API_KEY"] = "test-gemini-key"
os.environ["API_KEY"] = "test-api-key"
os.environ["ENVIRONMENT"] = "development"
# Tests record usage in the ledger without requiring budgets; the budget
# tests switch to "enforce" explicitly (production refuses "unrestricted").
os.environ["LLM_BUDGET_POLICY"] = "unrestricted"
# One attempt per call keeps provider-failure tests fast; retries are covered by
# tests/usage/test_metering.py with an injected sleep.
os.environ["LLM_MAX_ATTEMPTS"] = "1"
os.environ["WORKSPACE_ROOT"] = str(_TEST_WORKSPACE)
# Rate limiting is exercised by tests/security/test_rate_limits.py, which enables it explicitly; the rest of the
# suite issues hundreds of requests per user in seconds and must not depend on window timing.
os.environ["RATE_LIMIT_BACKEND"] = "disabled"
# The platform `db` fixture DROPS AND RECREATES ALL TABLES in this database
# for every test (tests/platform/conftest.py). By default it is a fresh
# SQLite file. To run the whole suite on PostgreSQL, point
# BUILDSPHERE_TEST_DATABASE_URL at a DISPOSABLE database — never a real one.
os.environ["DATABASE_URL"] = (
    os.environ.get("BUILDSPHERE_TEST_DATABASE_URL")
    or f"sqlite:///{_TEST_DB_DIR / 'platform_test.db'}"
)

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
