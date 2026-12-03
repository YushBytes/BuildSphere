"""App-level behavior: public health/root, retired legacy endpoints, request-size limit."""

import dataclasses
import os

import pytest
from fastapi.testclient import TestClient

import api as api_module
from src.platform.api.retired import RETIRED_LEGACY_AI_ROUTES

API_KEY = os.environ["API_KEY"]
AUTH = {"X-API-Key": API_KEY}


@pytest.fixture
def client():
    return TestClient(api_module.app)


# ── Health / root (public) ──────────────────────────────────────────


def test_health_is_public_and_reports_real_checks(client):
    body = client.get("/health").json()
    assert body["status"] == "healthy" and "modules" not in body
    assert body["checks"] == {"llm_api_key_configured": True, "database": "ok"}


def test_health_is_degraded_when_database_unreachable(client, monkeypatch):
    monkeypatch.setattr(api_module, "_database_check", lambda: "error")
    body = client.get("/health").json()
    assert body["status"] == "degraded" and body["checks"]["database"] == "error"


def test_health_is_degraded_without_llm_key(client, monkeypatch):
    monkeypatch.setattr(api_module, "settings", dataclasses.replace(api_module.settings, gemini_api_key=""))
    body = client.get("/health").json()
    assert body["status"] == "degraded" and body["checks"]["llm_api_key_configured"] is False


def test_root_is_public(client):
    assert client.get("/").json()["service"] == "BuildSphere API"


def test_platform_routes_require_the_api_key(client):
    assert client.post("/platform/users", json={"email": "a@example.com", "name": "A"}).status_code == 401
    r = client.post("/platform/users", json={"email": "a@example.com", "name": "A"}, headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


# ── Retired legacy pipeline (ADR-010) ───────────────────────────────


@pytest.mark.parametrize("path", sorted(RETIRED_LEGACY_AI_ROUTES))
def test_legacy_ai_endpoints_are_gone(client, path):
    r = client.post(path, json={"description": "a gym app", "tags": ["#X"], "project_dir": "x"}, headers=AUTH)
    assert r.status_code == 410
    body = r.json()
    assert body["code"] == "endpoint_retired" and body["replacement"] == RETIRED_LEGACY_AI_ROUTES[path]


def test_legacy_modules_no_longer_exist():
    import importlib

    for module in (
        "src.intent_parser.parser",
        "src.code_generator.generator",
        "src.self_healer.healer",
        "src.figma_classifier.classifier",
        "src.advisor.advisor",
        "src.boom.workers.executor",
    ):
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(module)


# ── Request size limit ──────────────────────────────────────────────


def test_declared_oversized_body_is_rejected_with_413(client, monkeypatch):
    big = "x" * (api_module.settings.max_request_bytes + 1)
    r = client.post("/platform/users", content=big, headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "payload_too_large"


def test_streamed_oversized_body_is_rejected_with_413(client):
    limit = api_module.settings.max_request_bytes

    def chunks():
        sent = 0
        while sent <= limit:
            yield b"x" * 65536
            sent += 65536

    r = client.post("/platform/users", content=chunks(), headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_bodies_within_the_limit_pass(client):
    # Reaches the route (a retired endpoint, so no database is needed): the middleware let it through.
    body = {"description": "x" * 1000}
    r = client.post("/parse-intent", json=body, headers=AUTH)
    assert r.status_code == 410 and r.json()["code"] == "endpoint_retired"

    def chunks():
        yield b'{"description": "'
        yield b"x" * 4096
        yield b'"}'

    r = client.post("/parse-intent", content=chunks(), headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code == 410
