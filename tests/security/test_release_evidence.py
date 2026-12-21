from dataclasses import replace

from src.config import get_settings
from src.platform import readiness
from tests.platform.conftest import db  # noqa: F401


def test_configured_provider_does_not_close_release_gate(db, monkeypatch):  # noqa: F811
    settings = replace(
        get_settings(),
        auth_mode="oidc",
        oidc_issuer="https://issuer.example/",
        oidc_client_id="placeholder",
        oidc_redirect_uri="https://buildsphere.example/api/auth/callback",
        secret_provider="vault",
    )
    monkeypatch.setattr(readiness, "get_settings", lambda: settings)
    result = readiness.evaluate(db)
    checks = {check["id"]: check for check in result["checks"]}
    assert checks["auth.production"]["status"] == "BLOCKED"
    assert checks["secrets.provider"]["status"] == "BLOCKED"
    assert checks["release.erasure"]["status"] == "BLOCKED"
    assert checks["release.pid_recovery"]["status"] == "BLOCKED"
    assert result["production_ready"] is False
