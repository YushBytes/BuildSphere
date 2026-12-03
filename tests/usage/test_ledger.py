"""Usage ledger and budgets: policy, scopes, limits, pricing, settlement, fail-closed, concurrency, API."""

import json
import os
import threading
from datetime import UTC, datetime, timedelta

import pytest

from src import config as config_module
from src.llm import LLMBudgetExceededError
from src.llm.base import TokenUsage
from src.llm.metering import UsageEstimate
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.usage import service as usage
from src.platform.usage.models import UsageLedgerEntry

API_KEY = os.environ["API_KEY"]
EST = UsageEstimate(provider="fake", model="fake-1", input_tokens=100, output_tokens=50)


@pytest.fixture()
def policy(monkeypatch):
    def _set(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        config_module.get_settings.cache_clear()

    _set(LLM_BUDGET_POLICY="enforce")
    yield _set
    config_module.get_settings.cache_clear()


def meter(project, user=None, **scope):
    return usage.LedgerMeter(
        get_session_factory(),
        usage.UsageScope(
            organization_id=project.organization_id, project_id=project.id, user_id=user.id if user else None, **scope
        ),
    )


def budget(db, project, user, *, scope_type="organization", scope_id=None, period="month", **limits):
    return usage.upsert_budget(
        db,
        organization_id=project.organization_id,
        scope_type=scope_type,
        scope_id=scope_id or project.organization_id,
        period=period,
        limit_requests=limits.get("requests"),
        limit_tokens=limits.get("tokens"),
        limit_cost_micros=limits.get("cost"),
        enabled=limits.get("enabled", True),
        actor_id=user.id,
    )


def entries(db):
    db.expire_all()
    return db.query(UsageLedgerEntry).order_by(UsageLedgerEntry.started_at).all()


# ── Policy ──────────────────────────────────────────────────────────────────


def test_enforce_without_an_organization_budget_denies(policy, project, user, db):
    with pytest.raises(LLMBudgetExceededError) as exc:
        meter(project, user).reserve(EST)
    assert exc.value.code == "NO_BUDGET_CONFIGURED" and entries(db) == []


def test_disabled_budget_does_not_count(policy, project, user, db):
    budget(db, project, user, enabled=False)
    with pytest.raises(LLMBudgetExceededError, match="No usage budget"):
        meter(project, user).reserve(EST)


def test_unrestricted_records_usage_without_budgets(policy, project, user, db):
    policy(LLM_BUDGET_POLICY="unrestricted")
    m = meter(project, user)
    m.settle(m.reserve(EST), outcome="succeeded", usage=TokenUsage(80, 20, 100), failure_category=None)
    [row] = entries(db)
    assert (row.status, row.input_tokens, row.output_tokens, row.usage_estimated) == ("settled", 80, 20, False)


@pytest.mark.parametrize("environment", ["production", "Production"])
def test_production_refuses_unrestricted(policy, environment):
    with pytest.raises(ValueError, match="not allowed"):
        policy(ENVIRONMENT=environment, LLM_BUDGET_POLICY="unrestricted")
        config_module.get_settings()


def test_invalid_policy_and_pricing_are_rejected(policy):
    with pytest.raises(ValueError):
        policy(LLM_BUDGET_POLICY="sometimes")
        config_module.get_settings()
    with pytest.raises(ValueError):
        policy(LLM_BUDGET_POLICY="enforce", LLM_PRICING="[1, 2]")
        config_module.get_settings()


# ── Limits ──────────────────────────────────────────────────────────────────


def test_request_limit(policy, project, user, db):
    budget(db, project, user, requests=2)
    m = meter(project, user)
    m.reserve(EST)
    m.reserve(EST)
    with pytest.raises(LLMBudgetExceededError, match="request budget"):
        m.reserve(EST)


def test_token_limit_counts_pending_reservations_then_actual_usage(policy, project, user, db):
    budget(db, project, user, tokens=400)
    m = meter(project, user)
    r1 = m.reserve(EST)  # 150 reserved
    m.reserve(EST)  # 300 reserved
    with pytest.raises(LLMBudgetExceededError, match="token budget"):
        m.reserve(EST)  # would be 450
    m.settle(r1, outcome="succeeded", usage=TokenUsage(10, 10, 20), failure_category=None)  # 150 -> 20
    m.reserve(EST)  # 20 + 150 + 150 = 320


def test_failed_attempt_without_usage_charges_the_reservation(policy, project, user, db):
    budget(db, project, user, tokens=200)
    m = meter(project, user)
    m.settle(m.reserve(EST), outcome="failed", usage=None, failure_category="LLMUnavailableError")
    [row] = entries(db)
    assert (row.outcome, row.input_tokens, row.output_tokens, row.usage_estimated) == ("failed", 100, 50, True)
    with pytest.raises(LLMBudgetExceededError):
        m.reserve(EST)  # 150 already charged + 150 > 200


def test_settlement_is_idempotent(policy, project, user, db):
    budget(db, project, user)
    m = meter(project, user)
    r = m.reserve(EST)
    m.settle(r, outcome="succeeded", usage=TokenUsage(1, 1, 2), failure_category=None)
    m.settle(r, outcome="failed", usage=None, failure_category="late")
    [row] = entries(db)
    assert (row.outcome, row.input_tokens) == ("succeeded", 1)


def test_cost_limit_requires_known_pricing(policy, project, user, db):
    budget(db, project, user, cost=1_000)
    with pytest.raises(LLMBudgetExceededError) as exc:
        meter(project, user).reserve(EST)
    assert exc.value.code == "PROVIDER_COST_UNKNOWN"
    policy(
        LLM_PRICING=json.dumps({"fake-1": {"input_per_mtok_micros": 2_000_000, "output_per_mtok_micros": 8_000_000}})
    )
    m = meter(project, user)
    r = m.reserve(EST)  # 100*2 + 50*8 = 600 (+1 rounding)
    with pytest.raises(LLMBudgetExceededError, match="cost budget"):
        m.reserve(EST)
    m.settle(r, outcome="succeeded", usage=TokenUsage(10, 10, 20), failure_category=None)
    row = entries(db)[0]
    assert row.cost_known and row.cost_micros == 101
    m.reserve(EST)


def test_project_member_run_and_task_scopes(policy, project, user, other_user, db):
    budget(db, project, user)
    budget(db, project, user, scope_type="project", scope_id=project.id, requests=3)
    budget(db, project, user, scope_type="member", scope_id=f"{project.organization_id}:{user.id}", requests=2)
    budget(db, project, user, scope_type="run", scope_id="run-1", requests=1)
    meter(project, user, run_id="run-1").reserve(EST)
    with pytest.raises(LLMBudgetExceededError, match="run"):
        meter(project, user, run_id="run-1").reserve(EST)
    meter(project, user, run_id="run-2").reserve(EST)
    with pytest.raises(LLMBudgetExceededError, match="member"):
        meter(project, user).reserve(EST)
    meter(project, other_user).reserve(EST)  # another member: project now at 3
    with pytest.raises(LLMBudgetExceededError, match="project"):
        meter(project, other_user).reserve(EST)


def test_task_and_run_token_caps(policy, project, user, db):
    policy(LLM_BUDGET_POLICY="unrestricted", LLM_TASK_MAX_TOKENS="200", LLM_RUN_MAX_TOKENS="350")
    meter(project, user, run_id="r", task_id="t1").reserve(EST)
    with pytest.raises(LLMBudgetExceededError) as exc:
        meter(project, user, run_id="r", task_id="t1").reserve(EST)
    assert exc.value.code == "TASK_TOKEN_CAP"
    meter(project, user, run_id="r", task_id="t2").reserve(EST)
    with pytest.raises(LLMBudgetExceededError) as exc:
        meter(project, user, run_id="r", task_id="t3").reserve(EST)
    assert exc.value.code == "RUN_TOKEN_CAP"


def test_hour_window_is_rolling(policy, project, user, db):
    budget(db, project, user, period="hour", requests=1)
    t0 = datetime.now(UTC)
    usage.LedgerMeter(get_session_factory(), usage.UsageScope(project.organization_id), clock=lambda: t0).reserve(EST)
    later = usage.LedgerMeter(
        get_session_factory(), usage.UsageScope(project.organization_id), clock=lambda: t0 + timedelta(minutes=61)
    )
    later.reserve(EST)


def test_window_starts():
    now = datetime(2026, 12, 3, 15, 30, tzinfo=UTC)
    assert usage.window_start("day", now) == datetime(2026, 12, 3, tzinfo=UTC)
    assert usage.window_start("month", now) == datetime(2026, 12, 1, tzinfo=UTC)
    assert usage.window_start("total", now) is None


def test_reservation_errors_fail_closed(policy, project, user, db, monkeypatch):
    budget(db, project, user)

    def broken(self, db):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(usage.LedgerMeter, "_applicable", broken)
    with pytest.raises(LLMBudgetExceededError) as exc:
        meter(project, user).reserve(EST)
    assert exc.value.code == "RESERVATION_UNAVAILABLE"


def test_concurrent_reservations_never_exceed_the_limit(policy, project, user, db):
    budget(db, project, user, requests=5)
    results = []
    lock = threading.Lock()

    def attempt():
        try:
            meter(project, user).reserve(EST)
            outcome = "ok"
        except LLMBudgetExceededError as exc:
            outcome = exc.code
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert results.count("ok") == 5, results
    assert set(results) <= {"ok", "BUDGET_EXHAUSTED"}
    assert len(entries(db)) == 5


# ── API ─────────────────────────────────────────────────────────────────────


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


def test_budget_api_requires_org_admin_and_validates_scope(client, db, project, user, other_user):
    url = f"/platform/organizations/{project.organization_id}/budgets"
    organizations_repo.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    body = {"scope_type": "project", "scope_id": project.id, "period": "day", "limit_tokens": 1000}
    assert client.put(url, json=body, headers=auth(other_user.id)).status_code == 403
    r = client.put(url, json=body, headers=auth(user.id))
    assert r.status_code == 200 and r.json()["scope_id"] == project.id
    assert client.get(url, headers=auth(other_user.id)).json()[0]["limit_tokens"] == 1000  # members may read
    assert client.put(url, json={"scope_type": "project", "period": "day"}, headers=auth(user.id)).status_code == 422
    assert client.put(url, json={**body, "limit_tokens": -1}, headers=auth(user.id)).status_code == 422
    assert client.put(url, json={**body, "surprise": 1}, headers=auth(user.id)).status_code == 422


def test_budgets_cannot_target_another_tenants_resources(client, db, project, user, other_user):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    db.commit()
    url_b = f"/platform/organizations/{org_b.id}/budgets"
    r = client.put(
        url_b, json={"scope_type": "project", "scope_id": project.id, "period": "day"}, headers=auth(other_user.id)
    )
    assert r.status_code == 404
    r = client.put(
        f"/platform/organizations/{project.organization_id}/budgets",
        json={"scope_type": "organization", "period": "day"},
        headers=auth(other_user.id),
    )
    assert r.status_code == 403
    assert (
        client.get(
            f"/platform/organizations/{project.organization_id}/budgets", headers=auth(other_user.id)
        ).status_code
        == 403
    )


def test_project_usage_is_visible_to_members_only(client, db, project, user, other_user, policy):
    policy(LLM_BUDGET_POLICY="unrestricted")
    m = meter(project, user)
    m.settle(m.reserve(EST), outcome="succeeded", usage=TokenUsage(7, 3, 10), failure_category=None)
    r = client.get(f"/v1/projects/{project.id}/usage", headers=auth(user.id))
    body = r.json()
    assert r.status_code == 200 and body["summary"]["total"] == {"requests": 1, "tokens": 10, "cost_micros": 0}
    assert body["entries_with_unknown_cost"] == 1 and body["entries"][0]["input_tokens"] == 7
    assert "prompt" not in json.dumps(body)
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    assert client.get(f"/v1/projects/{project.id}/usage", headers=auth(other_user.id)).status_code == 403


def test_budgets_of_another_organization_never_apply(policy, project, user, other_user, db):
    budget(db, project, user)
    org_b = organizations_repo.create(db, name="B", slug="b")
    db.commit()
    # A budget row owned by another organization that (maliciously) names our project id.
    usage.upsert_budget(
        db,
        organization_id=org_b.id,
        scope_type="project",
        scope_id=project.id,
        period="day",
        limit_requests=0,
        limit_tokens=None,
        limit_cost_micros=None,
        enabled=True,
        actor_id=other_user.id,
    )
    meter(project, user).reserve(EST)  # not blocked by the foreign row
