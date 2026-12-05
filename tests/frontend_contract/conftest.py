"""
Frontend contract fixtures (Phase 10). Opt-in (BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1): drives real backend flows
(fake LLM, fake sandbox runtime, fake delivery providers; no network, no keys) through the API and saves each JSON
response under web/src/test/fixtures/api/. The frontend's tests use these files, so the UI is tested against the
shapes the backend actually returns, not hand-written guesses.

    BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1 pytest -q tests/frontend_contract
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest

OUT = Path(__file__).resolve().parents[2] / "web" / "src" / "test" / "fixtures" / "api"
ENABLED = os.environ.get("BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES") == "1"

skip_unless_capturing = pytest.mark.skipif(
    not ENABLED, reason="frontend fixture capture is opt-in (BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1)"
)


def save(name: str, response: Any) -> Any:
    """Saves the JSON body of a successful response (or a plain value) and returns the decoded data."""
    if hasattr(response, "status_code"):
        assert 200 <= response.status_code < 300, f"{name}: {response.status_code} {response.text[:300]}"
        data = response.json()
    else:
        data = response
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return data
