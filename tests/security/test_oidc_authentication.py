"""
Production authentication (Phase 12, ADR-019), against a local OpenID Provider that signs real RS256 tokens.

Proves the relying party accepts exactly one thing: a fresh, single-use login started by this browser, whose
authorization code is exchanged with the right PKCE verifier and whose ID token carries a valid signature from the
issuer's keys, the right issuer, audience and nonce, and is within its validity window.
"""

import secrets
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select, update

from src.platform.auth.models import AuthIdentity, AuthLoginState, AuthSession
from src.platform.models import AuditLog, User, UserStatus

from .conftest import API_KEY, bearer, login


def test_a_verified_login_creates_a_server_side_session(client, db, idp):
    r = login(client, idp, return_to="/projects")
    assert r.status_code == 200, r.text
    body = r.json()
    token = body["session_token"]
    assert len(token) >= 40 and body["return_to"] == "/projects"
    me = client.get("/platform/users/me", headers=bearer(token))
    assert me.status_code == 200 and me.json()["email"] == "ada@example.com"
    # Only the hash of the session token is stored, and the identity is linked by (issuer, subject).
    row = db.execute(select(AuthSession)).scalar_one()
    assert row.token_hash != token and token not in row.token_hash
    link = db.execute(select(AuthIdentity)).scalar_one()
    assert (link.issuer, link.subject) == ("https://idp.test.example", "user-123")
    # PKCE: the verifier sent to the token endpoint is not stored any more after the callback.
    assert (
        idp.token_requests[0]["code_verifier"] and db.execute(select(AuthLoginState)).scalar_one().code_verifier == ""
    )
    # The confidential client authenticated at the token endpoint without putting its secret in the form body.
    assert "client_secret" not in idp.token_requests[0]


def test_the_development_header_is_ignored_in_oidc_mode(client, user, idp):
    assert client.get("/platform/users/me", headers={"X-API-Key": API_KEY, "X-User-Id": user.id}).status_code == 401
    assert client.get("/platform/users/me", headers={**bearer("forged-token"), "X-User-Id": user.id}).status_code == 401


def test_a_login_state_is_single_use_and_bound_to_its_browser(client, idp):
    binding = secrets.token_urlsafe(32)
    r = client.post("/auth/oidc/login", headers={"X-API-Key": API_KEY}, json={"binding": binding})
    code, state = idp.authorize(r.json()["authorization_url"])
    other_browser = client.post(
        "/auth/oidc/callback",
        headers={"X-API-Key": API_KEY},
        json={"code": code, "state": state, "binding": secrets.token_urlsafe(32)},
    )
    assert other_browser.status_code == 401 and other_browser.json()["code"] == "login_state_not_bound_to_this_browser"
    # Consumed by the failed attempt: the legitimate browser cannot reuse it either (login CSRF / replay).
    replay = client.post(
        "/auth/oidc/callback", headers={"X-API-Key": API_KEY}, json={"code": code, "state": state, "binding": binding}
    )
    assert replay.status_code == 401 and replay.json()["code"] == "login_state_already_used"
    unknown = client.post(
        "/auth/oidc/callback",
        headers={"X-API-Key": API_KEY},
        json={"code": code, "state": "never-issued", "binding": binding},
    )
    assert unknown.json()["code"] == "invalid_login_state"


def test_an_expired_login_state_is_refused(client, db, idp):
    binding = secrets.token_urlsafe(32)
    r = client.post("/auth/oidc/login", headers={"X-API-Key": API_KEY}, json={"binding": binding})
    code, state = idp.authorize(r.json()["authorization_url"])
    db.execute(update(AuthLoginState).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    r = client.post(
        "/auth/oidc/callback", headers={"X-API-Key": API_KEY}, json={"code": code, "state": state, "binding": binding}
    )
    assert r.json()["code"] == "login_state_expired"


@pytest.mark.parametrize(
    "tamper",
    [
        {"overrides": {"aud": "someone-else"}},
        {"overrides": {"iss": "https://evil.example"}},
        {"overrides": {"exp": 1_000}},
        {"overrides": {"iat": 4_000_000_000, "exp": 4_000_000_300}},
        {"overrides": {"nbf": 4_000_000_000}},
        {"overrides": {"nonce": "attacker-nonce"}},
        {"overrides": {"aud": ["buildsphere-web", "other"], "azp": "other"}},
        {"header_overrides": {"alg": "none"}},
        {"header_overrides": {"alg": "HS256"}},
        {"header_overrides": {"kid": "unknown-key"}},
        {"sign_with": "other-key"},
    ],
    ids=[
        "audience",
        "issuer",
        "expired",
        "issued-in-future",
        "not-yet-valid",
        "nonce",
        "authorized-party",
        "alg-none",
        "hmac-key-confusion",
        "unknown-kid",
        "wrong-signer",
    ],
)
def test_unverifiable_id_tokens_never_create_a_session(client, db, idp, tamper):
    if tamper.get("sign_with") == "other-key":
        idp.sign_with = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    idp.overrides.update(tamper.get("overrides", {}))
    idp.header_overrides.update(tamper.get("header_overrides", {}))
    r = login(client, idp)
    assert r.status_code == 401 and r.json() == {"code": "login_rejected", "detail": "Authentication failed."}
    assert db.execute(select(AuthSession)).first() is None


def test_a_wrong_pkce_verifier_is_refused_by_the_provider(client, db, idp):
    binding = secrets.token_urlsafe(32)
    r = client.post("/auth/oidc/login", headers={"X-API-Key": API_KEY}, json={"binding": binding})
    code, state = idp.authorize(r.json()["authorization_url"])
    idp.codes[code]["challenge"] = "a-different-challenge"
    r = client.post(
        "/auth/oidc/callback", headers={"X-API-Key": API_KEY}, json={"code": code, "state": state, "binding": binding}
    )
    assert r.status_code == 401 and db.execute(select(AuthSession)).first() is None


def test_identities_are_never_linked_by_email_alone(client, db, idp, user):
    # `user` already exists with alice@example.com; an IdP account claiming the same address is NOT linked to it.
    r = login(client, idp, subject="attacker", email="alice@example.com")
    assert r.status_code == 403 and r.json()["code"] == "identity_not_linked"
    assert db.execute(select(AuthIdentity)).first() is None


def test_unlinked_identities_are_refused_without_auto_provisioning(client, env, idp):
    env(OIDC_AUTO_PROVISION="false")
    r = login(client, idp)
    assert r.status_code == 403 and r.json()["code"] == "identity_not_linked"


def test_new_accounts_need_a_verified_email(client, idp):
    r = login(client, idp, email=None)
    assert r.status_code == 403 and r.json()["code"] == "verified_email_required"


def test_login_never_grants_organization_membership(client, idp, organization):
    token = login(client, idp).json()["session_token"]
    assert client.get("/platform/organizations", headers=bearer(token)).json() == []
    assert client.get(f"/platform/organizations/{organization.id}", headers=bearer(token)).status_code in (403, 404)


def test_sessions_expire_idle_and_absolutely(client, db, idp):
    token = login(client, idp).json()["session_token"]
    db.execute(update(AuthSession).values(idle_expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert client.get("/platform/users/me", headers=bearer(token)).status_code == 401
    token2 = login(client, idp).json()["session_token"]
    db.execute(
        update(AuthSession)
        .where(AuthSession.revoked_at.is_(None))
        .values(
            expires_at=datetime.now(UTC) - timedelta(seconds=1), idle_expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
    )
    db.commit()
    assert client.get("/platform/users/me", headers=bearer(token2)).status_code == 401


def test_logout_and_revocation(client, db, idp):
    a = login(client, idp).json()["session_token"]
    b = login(client, idp).json()["session_token"]
    sessions = client.get("/auth/sessions", headers=bearer(a)).json()["items"]
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1 and "token" not in str(sessions)
    out = client.post("/auth/logout", headers=bearer(a)).json()
    assert out == {"revoked": True, "end_session_url": "https://idp.test.example/logout"}
    assert client.get("/platform/users/me", headers=bearer(a)).status_code == 401
    assert client.get("/platform/users/me", headers=bearer(b)).status_code == 200
    assert client.post("/auth/sessions/revoke-all", headers=bearer(b)).json()["revoked"] == 1
    assert client.get("/platform/users/me", headers=bearer(b)).status_code == 401


def test_disabled_users_cannot_log_in_or_use_sessions(client, db, idp):
    token = login(client, idp).json()["session_token"]
    u = db.execute(select(User).where(User.email == "ada@example.com")).scalar_one()
    u.status = UserStatus.DISABLED
    db.commit()
    assert client.get("/platform/users/me", headers=bearer(token)).status_code == 403
    assert login(client, idp).status_code == 403


def test_return_to_cannot_redirect_off_site(client, idp):
    for target in ("https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"):
        assert login(client, idp, return_to=target).json()["return_to"] == "/"


def test_audit_records_logins_without_tokens(client, db, idp):
    token = login(client, idp).json()["session_token"]
    rows = db.execute(select(AuditLog).where(AuditLog.action.like("auth.%"))).scalars().all()
    assert {r.action for r in rows} >= {"auth.login", "auth.user_provisioned"}
    assert all(token not in str(r.metadata_) for r in rows)


def test_auth_routes_need_the_service_key(client, idp):
    assert client.post("/auth/oidc/login", json={"binding": "x" * 40}).status_code == 401
    assert client.get("/auth/config").status_code == 401
    cfg = client.get("/auth/config", headers={"X-API-Key": API_KEY}).json()
    assert cfg["mode"] == "oidc" and cfg["oidc_configured"] is True and "secret" not in str(cfg).lower()


def test_oidc_routes_are_unavailable_in_development_identity_mode(client, env):
    env(AUTH_MODE="dev_header")
    r = client.post("/auth/oidc/login", headers={"X-API-Key": API_KEY}, json={"binding": "x" * 40})
    assert r.status_code == 404 and r.json()["code"] == "oidc_not_enabled"
