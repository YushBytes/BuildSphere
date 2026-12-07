"""
Production configuration validation, rate limiting, least-privilege run controls, usage reconciliation and
observability (Phase 12).
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from src import config as config_module
from src.platform import ratelimit
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as orgs
from src.platform.repositories import users as users_repo
from src.platform.usage.models import UsageLedgerEntry
from src.platform.usage.service import reconcile_stale_reservations

from .conftest import API_KEY

GOOD_PRODUCTION = {
    "ENVIRONMENT": "production",
    "LLM_BUDGET_POLICY": "enforce",
    "AUTH_MODE": "oidc",
    "ALLOW_DEV_IDENTITY_HEADER": "false",
    "OIDC_ISSUER": "https://login.example.com",
    "OIDC_CLIENT_ID": "buildsphere",
    "OIDC_REDIRECT_URI": "https://app.example.com/api/auth/callback",
    "API_KEY": "k" * 40,
    "DATABASE_URL": "postgresql+psycopg2://bs:pw@db:5432/bs",
    "CORS_ALLOWED_ORIGINS": "https://app.example.com",
    "RATE_LIMIT_BACKEND": "database",
    "SECRET_PROVIDER": "disabled",
    "FAKE_LLM_SCRIPT": "",
    "LLM_PROVIDER": "gemini",
    "SANDBOX_BACKEND": "disabled",
    "DELIVERY_FAKE_PROVIDERS": "false",
    "DELIVERY_SECRET_PROVIDER": "disabled",
}


def auth(user_id: str) -> dict[str, str]:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


# ── production configuration ────────────────────────────────────────────────


def test_a_complete_production_configuration_starts(env):
    env(**GOOD_PRODUCTION)
    s = config_module.get_settings()
    assert s.is_production and s.auth_mode == "oidc" and not s.allow_dev_identity_header
    assert config_module.production_problems(s) == []


@pytest.mark.parametrize(
    "override,problem",
    [
        ({"AUTH_MODE": "dev_header"}, "AUTH_MODE must be oidc"),
        ({"ALLOW_DEV_IDENTITY_HEADER": "true"}, "ALLOW_DEV_IDENTITY_HEADER"),
        ({"OIDC_ISSUER": "http://login.example.com"}, "OIDC_ISSUER"),
        ({"OIDC_CLIENT_ID": ""}, "OIDC_CLIENT_ID"),
        ({"API_KEY": "short"}, "API_KEY"),
        ({"DATABASE_URL": "sqlite:///x.db"}, "PostgreSQL"),
        ({"CORS_ALLOWED_ORIGINS": "*"}, "CORS"),
        ({"CORS_ALLOWED_ORIGINS": "http://app.example.com"}, "CORS"),
        ({"RATE_LIMIT_BACKEND": "disabled"}, "RATE_LIMIT_BACKEND"),
        ({"SECRET_PROVIDER": "vault", "VAULT_ADDR": "http://vault:8200"}, "VAULT_ADDR"),
        ({"FAKE_LLM_SCRIPT": "{}"}, "FAKE_LLM_SCRIPT"),
        ({"METRICS_TOKEN": "short"}, "METRICS_TOKEN"),
    ],
)
def test_insecure_production_settings_prevent_startup(env, override, problem):
    env(**{**GOOD_PRODUCTION, **override})
    with pytest.raises(ValueError, match=problem):
        config_module.get_settings()


@pytest.mark.parametrize(
    "override,message",
    [
        ({"SECRET_PROVIDER": "memory"}, "memory"),
        ({"LLM_PROVIDER": "fake"}, "fake"),
        ({"DELIVERY_FAKE_PROVIDERS": "true"}, "FAKE"),
        ({"SANDBOX_BACKEND": "fake"}, "fake"),
        ({"LLM_BUDGET_POLICY": "unrestricted"}, "unrestricted"),
        ({"OIDC_ALGORITHMS": "HS256"}, "OIDC_ALGORITHMS"),
    ],
)
def test_development_conveniences_are_refused_in_production(env, override, message):
    env(**{**GOOD_PRODUCTION, **override})
    with pytest.raises(ValueError, match=message):
        config_module.get_settings()


# ── rate limiting ───────────────────────────────────────────────────────────


def test_per_user_limits_answer_429_with_retry_after(client, user, env, monkeypatch):
    env(RATE_LIMIT_BACKEND="database", RATE_LIMIT_USER_PER_MINUTE="5", RATE_LIMIT_IP_PER_MINUTE="1000")
    # Keep every request in the same fixed window even when the test runs near a minute boundary.
    fixed_now = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz else fixed_now.replace(tzinfo=None)

    monkeypatch.setattr(ratelimit, "datetime", FrozenDateTime)
    codes = [client.get("/platform/users/me", headers=auth(user.id)).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    r = client.get("/platform/users/me", headers=auth(user.id))
    assert r.json()["code"] == "rate_limited" and 1 <= int(r.headers["Retry-After"]) <= 60


def test_per_ip_auth_route_and_organization_limits(client, user, project, env, wired_registry):
    env(
        RATE_LIMIT_BACKEND="database",
        RATE_LIMIT_IP_PER_MINUTE="1000",
        RATE_LIMIT_AUTH_PER_MINUTE="2",
        RATE_LIMIT_ORG_PER_MINUTE="3",
        RATE_LIMIT_USER_PER_MINUTE="1000",
    )
    auth_codes = [client.get("/auth/config", headers={"X-API-Key": API_KEY}).status_code for _ in range(3)]
    assert auth_codes == [200, 200, 429]
    org_codes = [client.get(f"/v1/projects/{project.id}/runs", headers=auth(user.id)).status_code for _ in range(4)]
    assert org_codes == [200, 200, 200, 429]
    env(RATE_LIMIT_IP_PER_MINUTE="1")
    assert client.get("/", headers={}).status_code == 429  # ip limit already exceeded in this window
    assert client.get("/health/live").status_code == 200  # health probes are never rate limited


def test_concurrent_requests_are_counted_exactly(env):
    env(RATE_LIMIT_BACKEND="database")
    from src.platform.database import Base, get_engine

    Base.metadata.create_all(get_engine())
    key, results, errors = f"test:{uuid.uuid4()}", [], []

    def worker() -> None:
        try:
            for _ in range(10):
                try:
                    results.append(ratelimit.hit(get_session_factory(), key, 25))
                except ratelimit.RateLimited:
                    results.append(-1)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    allowed = [r for r in results if r > 0]
    assert len(allowed) == 25 and results.count(-1) == 15  # exactly the limit, across threads


def test_windows_reset_and_limits_do_not_leak_between_keys(env):
    env(RATE_LIMIT_BACKEND="database")
    from src.platform.database import Base, get_engine

    Base.metadata.create_all(get_engine())
    t0 = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)
    f = get_session_factory()
    ratelimit.hit(f, "k:a", 1, now=t0)
    with pytest.raises(ratelimit.RateLimited):
        ratelimit.hit(f, "k:a", 1, now=t0)
    assert ratelimit.hit(f, "k:b", 1, now=t0) == 1
    assert ratelimit.hit(f, "k:a", 1, now=t0 + timedelta(minutes=1)) == 1


# ── least privilege for cancel / resume ─────────────────────────────────────


@pytest.fixture()
def wired_registry():
    """These tests call run endpoints, which need the app's workflow registry (other tests may have replaced it)."""
    import api as api_module
    from src.workflows.definitions import build_registry

    original = getattr(api_module.app.state, "boom_registry", None)
    api_module.app.state.boom_registry = build_registry()
    yield api_module.app.state.boom_registry
    api_module.app.state.boom_registry = original


@pytest.fixture()
def roles(db, organization, user, wired_registry):
    def make(role):
        u = users_repo.create(db, email=f"{role.value}-{uuid.uuid4().hex[:6]}@example.com", name=role.value)
        orgs.add_member(db, organization_id=organization.id, user_id=u.id, role=role)
        return u

    admin, starter, other = make(MembershipRole.ADMIN), make(MembershipRole.MEMBER), make(MembershipRole.MEMBER)
    outsider = users_repo.create(db, email=f"out-{uuid.uuid4().hex[:6]}@example.com", name="Out")
    db.commit()
    return {"owner": user, "admin": admin, "starter": starter, "other": other, "outsider": outsider}


def _generic_run(db, project, created_by):
    """A generic (unowned) run row started by `created_by`; the permission check runs before any state change."""
    from src.boom.engine.models import WorkflowRun

    run = WorkflowRun(
        organization_id=project.organization_id,
        project_id=project.id,
        workflow_type="engineering_plan",
        workflow_version=1,
        status="running",
        input={},
        created_by=created_by,
    )
    db.add(run)
    db.commit()
    return run


@pytest.mark.parametrize(
    "who,allowed", [("owner", True), ("admin", True), ("starter", True), ("other", False), ("outsider", False)]
)
def test_generic_run_cancel_needs_the_initiator_or_an_admin(client, db, project, roles, who, allowed):
    run = _generic_run(db, project, roles["starter"].id)
    r = client.post(f"/v1/projects/{project.id}/runs/{run.id}/cancel", headers=auth(roles[who].id))
    if allowed:
        assert r.status_code in (200, 409), r.text  # 409 only if the engine refuses the state, never for the role
    else:
        assert r.status_code == 403


@pytest.mark.parametrize("who,allowed", [("admin", True), ("starter", True), ("other", False), ("outsider", False)])
def test_generic_run_resume_needs_the_initiator_or_an_admin(client, db, project, roles, who, allowed):
    run = _generic_run(db, project, roles["starter"].id)
    run.status = "failed"
    db.commit()
    r = client.post(f"/v1/projects/{project.id}/runs/{run.id}/resume", headers=auth(roles[who].id))
    assert (r.status_code != 403) is allowed


# ── usage reservation reconciliation (ADR-008) ──────────────────────────────


def test_abandoned_reservations_are_charged_not_released(db, organization, project):
    old = UsageLedgerEntry(
        organization_id=organization.id,
        project_id=project.id,
        provider="gemini",
        model="m",
        status="reserved",
        reserved_input_tokens=100,
        reserved_output_tokens=50,
        reserved_cost_micros=7,
        started_at=datetime.now(UTC) - timedelta(hours=2),
    )
    fresh = UsageLedgerEntry(
        organization_id=organization.id,
        project_id=project.id,
        provider="gemini",
        model="m",
        status="reserved",
        reserved_input_tokens=10,
        reserved_output_tokens=5,
        started_at=datetime.now(UTC),
    )
    db.add_all([old, fresh])
    db.commit()
    assert reconcile_stale_reservations(db, older_than_seconds=3600) == 1
    assert reconcile_stale_reservations(db, older_than_seconds=3600) == 0  # idempotent
    db.expire_all()
    row = db.get(UsageLedgerEntry, old.id)
    assert (row.status, row.outcome, row.input_tokens, row.output_tokens, row.cost_micros, row.usage_estimated) == (
        "settled",
        "abandoned",
        100,
        50,
        7,
        True,
    )
    assert db.get(UsageLedgerEntry, fresh.id).status == "reserved"


def test_organization_usage_separates_estimates_and_unknown_cost(client, db, organization, user):
    db.add(
        UsageLedgerEntry(
            organization_id=organization.id,
            provider="gemini",
            model="m",
            status="settled",
            reserved_input_tokens=1,
            reserved_output_tokens=1,
            input_tokens=10,
            output_tokens=5,
            cost_known=False,
            usage_estimated=True,
            started_at=datetime.now(UTC),
        )
    )
    db.commit()
    u = client.get(f"/platform/organizations/{organization.id}/usage", headers=auth(user.id)).json()
    assert (
        u["provider_attempts"] == 1 and u["attempts_with_estimated_usage"] == 1 and u["attempts_with_unknown_cost"] == 1
    )
    assert u["known_cost_micros"] == 0 and "estimate" in u["cost_basis"]


# ── observability and health ────────────────────────────────────────────────


def test_request_ids_are_echoed_or_generated_safely(client):
    r = client.get("/health/live", headers={"X-Request-Id": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    r = client.get("/health/live", headers={"X-Request-Id": "bad id\nwith newline"})
    assert r.headers["x-request-id"] != "bad id\nwith newline" and len(r.headers["x-request-id"]) == 16


def test_metrics_need_credentials_and_have_bounded_labels(client, user, project):
    client.get(f"/v1/projects/{project.id}/runs", headers=auth(user.id))
    assert client.get("/metrics").status_code == 401
    text = client.get("/metrics", headers={"X-API-Key": API_KEY}).text
    assert 'route="/v1/projects/{project_id}/runs"' in text
    assert project.id not in text and user.id not in text  # no identifiers as label values
    assert "buildsphere_queue_depth" in text and "buildsphere_metrics_domain_up 1" in text


def test_liveness_and_readiness_are_separate_and_reveal_nothing_sensitive(client, db):
    assert client.get("/health/live").json() == {"status": "alive"}
    r = client.get("/health/ready")
    body = r.json()
    assert set(body["checks"]) >= {"database", "migrations"}
    assert "sqlite" not in r.text and "postgresql" not in r.text and "test-api-key" not in r.text
