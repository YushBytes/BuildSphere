import os

import pytest
from fastapi.testclient import TestClient

import api as api_module

API_KEY = os.environ["API_KEY"]
AUTH = {"X-API-Key": API_KEY}


@pytest.fixture
def client():
    return TestClient(api_module.app)


FAKE_MANIFEST = {
    "business_type": "gym", "business_name": "Test", "plugins": ["google_auth"],
    "db_tables": ["users"], "ui_components": ["LoginButton"], "api_routes": ["/api/auth"],
    "env_vars": [],
}
FAKE_TAG_RESULT = {
    "tag": "#X", "component": "X", "plugin": "google_auth", "backend_action": "a",
    "api_route": "/api/auth", "db_table": "users", "props": [], "description": "d",
    "confidence": "exact",
}


# ── Health / root (public) ──────────────────────────────────────────
def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"


def test_health_reports_real_checks_not_hardcoded_modules(client):
    body = client.get("/health").json()
    assert "modules" not in body
    assert body["checks"]["llm_api_key_configured"] is True
    assert body["checks"]["database"] == "ok"  # the test SQLite database answers SELECT 1


def test_health_is_degraded_when_database_unreachable(client, monkeypatch):
    import api as api_module
    monkeypatch.setattr(api_module, "_database_check", lambda: "error")
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"] == "error"


def test_health_is_degraded_without_llm_key(client, monkeypatch):
    import dataclasses
    import api as api_module
    monkeypatch.setattr(api_module, "settings", dataclasses.replace(api_module.settings, gemini_api_key=""))
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["llm_api_key_configured"] is False


def test_root_is_public(client):
    r = client.get("/")
    assert r.status_code == 200


# ── Authentication ───────────────────────────────────────────────────
def test_missing_api_key_is_rejected(client):
    r = client.post("/parse-intent", json={"description": "a gym"})
    assert r.status_code == 401


def test_invalid_api_key_is_rejected(client):
    r = client.post("/parse-intent", json={"description": "a gym"}, headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


def test_valid_api_key_is_accepted(client, monkeypatch):
    monkeypatch.setattr(api_module, "parse_intent", lambda desc: FAKE_MANIFEST)
    r = client.post("/parse-intent", json={"description": "a gym"}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["success"] is True


# ── parse-intent ─────────────────────────────────────────────────────
def test_parse_intent_success(client, monkeypatch):
    monkeypatch.setattr(api_module, "parse_intent", lambda desc: FAKE_MANIFEST)
    r = client.post("/parse-intent", json={"description": "a gym website"}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["manifest"]["business_type"] == "gym"


def test_parse_intent_empty_description_rejected(client):
    r = client.post("/parse-intent", json={"description": ""}, headers=AUTH)
    assert r.status_code == 422


def test_parse_intent_whitespace_only_description_rejected(client):
    r = client.post("/parse-intent", json={"description": "   "}, headers=AUTH)
    assert r.status_code == 422


def test_parse_intent_upstream_failure_is_not_leaked(client, monkeypatch):
    def boom(desc):
        raise ValueError("Gemini returned non-JSON output:\nsecret internal detail")
    monkeypatch.setattr(api_module, "parse_intent", boom)
    r = client.post("/parse-intent", json={"description": "a gym"}, headers=AUTH)
    assert r.status_code == 502
    assert "secret internal detail" not in r.text


# ── classify-tag / classify-tags ─────────────────────────────────────
def test_classify_tag_success(client, monkeypatch):
    monkeypatch.setattr(api_module, "classify_tag", lambda tag: FAKE_TAG_RESULT)
    r = client.post("/classify-tag", json={"tag": "#UserRegistration"}, headers=AUTH)
    assert r.status_code == 200


def test_classify_tags_success(client, monkeypatch):
    monkeypatch.setattr(
        api_module, "classify_figma_file",
        lambda tags: {"total_tags": 1, "components": [FAKE_TAG_RESULT]},
    )
    r = client.post("/classify-tags", json={"tags": ["#UserRegistration"]}, headers=AUTH)
    assert r.status_code == 200


def test_classify_tags_requires_nonempty_list(client):
    r = client.post("/classify-tags", json={"tags": []}, headers=AUTH)
    assert r.status_code == 422


# ── generate-project ─────────────────────────────────────────────────
def test_generate_project_success(client, monkeypatch):
    monkeypatch.setattr(api_module, "parse_intent", lambda desc: FAKE_MANIFEST)
    monkeypatch.setattr(api_module, "generate_project", lambda manifest, tags: {"output_dir": "x", "files_generated": 1})
    r = client.post("/generate-project", json={"description": "a gym", "tags": []}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["success"] is True


# ── advise-business ──────────────────────────────────────────────────
def test_advise_business_success(client, monkeypatch):
    monkeypatch.setattr(api_module, "parse_intent", lambda desc: FAKE_MANIFEST)
    monkeypatch.setattr(api_module, "advise", lambda manifest: {"business_name": "Test"})
    r = client.post("/advise-business", json={"description": "a gym"}, headers=AUTH)
    assert r.status_code == 200


# ── heal-project security ─────────────────────────────────────────────
def test_heal_project_path_traversal_rejected(client):
    r = client.post("/heal-project", json={"project_dir": "../../etc"}, headers=AUTH)
    assert r.status_code == 422


def test_heal_project_absolute_path_rejected(client):
    r = client.post("/heal-project", json={"project_dir": "/etc/passwd"}, headers=AUTH)
    assert r.status_code == 422


def test_heal_project_nested_slash_rejected(client):
    r = client.post("/heal-project", json={"project_dir": "foo/bar"}, headers=AUTH)
    assert r.status_code == 422


def test_heal_project_nonexistent_slug_returns_404(client):
    r = client.post("/heal-project", json={"project_dir": "does-not-exist-xyz"}, headers=AUTH)
    assert r.status_code == 404


def test_heal_project_valid_slug_succeeds(client, monkeypatch, workspace_root):
    project_dir = workspace_root / "my-test-project"
    project_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(api_module, "heal_project", lambda path: {"success": True, "status": "healed"})
    r = client.post("/heal-project", json={"project_dir": "my-test-project"}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["report"]["status"] == "healed"


# ── input validation / abuse limits ───────────────────────────────────
def test_oversized_description_rejected(client):
    huge = "a" * 100_000
    r = client.post("/parse-intent", json={"description": huge}, headers=AUTH)
    assert r.status_code == 422


def test_oversized_tag_list_rejected(client):
    r = client.post("/classify-tags", json={"tags": ["#x"] * 500}, headers=AUTH)
    assert r.status_code == 422
