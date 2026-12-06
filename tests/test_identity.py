"""Provider-neutral identity boundary: dev_header is an unverified stub; unknown modes fail closed."""

import pytest
from starlette.requests import Request

from src import config as config_module
from src.platform.identity import DevHeaderResolver, resolver_for


def _request(headers):
    return Request({"type": "http", "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def test_dev_header_principal_is_explicitly_unverified():
    principal = DevHeaderResolver().resolve(_request({"X-User-Id": "u-1"}))
    assert principal.user_id == "u-1" and principal.method == "dev_header" and principal.verified is False


@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "   "}, {"X-User-Id": "x" * 65}])
def test_missing_or_malformed_identity_resolves_to_none(headers):
    assert DevHeaderResolver().resolve(_request(headers)) is None


def test_unknown_modes_are_refused(monkeypatch):
    with pytest.raises(ValueError, match="not supported"):
        resolver_for("saml")
    with pytest.raises(ValueError, match="database session"):
        resolver_for("oidc")  # the session resolver needs the database; it never falls back to a header
    monkeypatch.setenv("AUTH_MODE", "header-trust")
    config_module.get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="AUTH_MODE"):
            config_module.get_settings()
    finally:
        monkeypatch.delenv("AUTH_MODE")
        config_module.get_settings.cache_clear()
