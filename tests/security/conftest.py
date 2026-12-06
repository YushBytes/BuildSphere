"""
Security test fixtures (Phase 12).

`LocalIdP` is a deterministic OpenID Provider for tests only: it signs real RS256 ID tokens with a fresh key, serves
discovery and JWKS, and enforces PKCE (S256) at its token endpoint. It is reached through an injected transport,
never the network. Individual tests ask it to misbehave (wrong audience, expired token, wrong nonce, unsigned token,
unknown key, ...) to prove the relying party rejects each case.
"""

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src import config as config_module
from src.platform.auth import service as auth_service
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401
from tests.sandbox.conftest import sandbox_env  # noqa: F401

ISSUER = "https://idp.test.example"
CLIENT_ID = "buildsphere-web"
REDIRECT = "https://app.test.example/api/auth/callback"
API_KEY = "test-api-key"


def _b64(n: int) -> str:
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@dataclass
class LocalIdP:
    key: Any = field(default_factory=lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048))
    kid: str = "k1"
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    overrides: dict[str, Any] = field(default_factory=dict)
    sign_with: Any = None  # a different key (unknown signer)
    header_overrides: dict[str, Any] = field(default_factory=dict)
    token_requests: list[dict[str, str]] = field(default_factory=list)

    def pem(self) -> str:
        return self.key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode()

    def jwks(self) -> dict:
        pub = self.key.public_key().public_numbers()
        return {
            "keys": [{"kty": "RSA", "kid": self.kid, "use": "sig", "alg": "RS256", "n": _b64(pub.n), "e": _b64(pub.e)}]
        }

    def authorize(
        self,
        authorization_url: str,
        *,
        subject: str = "user-123",
        email: str | None = "ada@example.com",
        email_verified: bool = True,
    ) -> tuple[str, str]:
        """Simulates the user signing in at the provider: returns (code, state) for the callback."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(authorization_url).query))
        assert q["response_type"] == "code" and q["code_challenge_method"] == "S256" and q["client_id"] == CLIENT_ID
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "nonce": q["nonce"],
            "challenge": q["code_challenge"],
            "sub": subject,
            "email": email,
            "email_verified": email_verified,
            "redirect_uri": q["redirect_uri"],
        }
        return code, q["state"]

    def id_token(self, grant: dict[str, Any]) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "sub": grant["sub"],
            "aud": CLIENT_ID,
            "iat": now,
            "exp": now + 300,
            "nonce": grant["nonce"],
            "name": "Ada Lovelace",
        }
        if grant.get("email"):
            claims.update(email=grant["email"], email_verified=grant["email_verified"])
        claims.update(self.overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        headers = {"kid": self.kid, **self.header_overrides}
        alg = headers.pop("alg", "RS256")
        if alg == "none":
            return jwt.encode(claims, None, algorithm="none", headers=headers)
        if alg == "HS256":
            return jwt.encode(claims, "shared-secret-confusion-attempt-0123456789", algorithm="HS256", headers=headers)
        return jwt.encode(claims, self.sign_with or self.key, algorithm=alg, headers=headers)

    def transport(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        if url == ISSUER + "/.well-known/openid-configuration":
            return 200, json.dumps(
                {
                    "issuer": ISSUER,
                    "authorization_endpoint": ISSUER + "/authorize",
                    "token_endpoint": ISSUER + "/token",
                    "jwks_uri": ISSUER + "/jwks",
                    "end_session_endpoint": ISSUER + "/logout",
                }
            ).encode()
        if url == ISSUER + "/jwks":
            return 200, json.dumps(self.jwks()).encode()
        if url == ISSUER + "/token" and method == "POST":
            form = dict(urllib.parse.parse_qsl((body or b"").decode()))
            self.token_requests.append(form)
            grant = self.codes.pop(form.get("code", ""), None)
            if grant is None:
                return 400, json.dumps({"error": "invalid_grant"}).encode()
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            )
            if challenge != grant["challenge"] or form.get("redirect_uri") != grant["redirect_uri"]:
                return 400, json.dumps({"error": "invalid_grant"}).encode()
            return 200, json.dumps(
                {"access_token": "opaque-access", "token_type": "Bearer", "id_token": self.id_token(grant)}
            ).encode()
        return 404, b"{}"


@pytest.fixture()
def env(monkeypatch):
    """Sets environment variables and reloads settings; restored after the test."""

    def _apply(**values: str | None) -> None:
        for k, v in values.items():
            if v is None:
                monkeypatch.delenv(k, raising=False)
            else:
                monkeypatch.setenv(k, v)
        config_module.get_settings.cache_clear()

    yield _apply
    monkeypatch.undo()
    config_module.get_settings.cache_clear()


@pytest.fixture()
def idp(env):
    provider = LocalIdP()
    env(
        AUTH_MODE="oidc",
        OIDC_ISSUER=ISSUER,
        OIDC_CLIENT_ID=CLIENT_ID,
        OIDC_REDIRECT_URI=REDIRECT,
        OIDC_AUTO_PROVISION="true",
        OIDC_CLIENT_SECRET="client-secret-for-tests",
    )
    auth_service.set_transport_for_tests(provider.transport)
    yield provider
    auth_service.set_transport_for_tests(None)


def login(
    client,  # noqa: F811
    idp: LocalIdP,
    *,
    binding: str | None = None,
    subject: str = "user-123",
    email: str | None = "ada@example.com",
    return_to: str | None = None,
    callback_binding: str | None = None,
):
    """Runs the whole browser-side flow through the API; returns the callback response."""
    binding = binding or secrets.token_urlsafe(32)
    r = client.post(
        "/auth/oidc/login", headers={"X-API-Key": API_KEY}, json={"binding": binding, "return_to": return_to}
    )
    assert r.status_code == 200, r.text
    code, state = idp.authorize(r.json()["authorization_url"], subject=subject, email=email)
    return client.post(
        "/auth/oidc/callback",
        headers={"X-API-Key": API_KEY},
        json={"code": code, "state": state, "binding": callback_binding or binding},
    )


def bearer(token: str) -> dict[str, str]:
    return {"X-API-Key": API_KEY, "Authorization": f"Bearer {token}"}
