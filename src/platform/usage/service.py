"""
Usage ledger, reservations and budgets (ADR-008).

Reservation (per provider attempt), in ONE short transaction:
1. find the enabled budgets that apply to the caller's scope
   (organization, project, member, run, task);
2. under `enforce`, require an enabled organization budget
   (NO_BUDGET_CONFIGURED otherwise — production never defaults to unlimited);
3. lock each applicable budget row (UPDATE lock_version, in id order to
   avoid deadlocks) so concurrent reservations against the same budget
   serialize;
4. compute consumption in the budget's window (reserved amounts for pending
   reservations, actual amounts for settled ones) and reject if the new
   reservation would exceed any limit; a cost limit with unknown model
   pricing is rejected (PROVIDER_COST_UNKNOWN);
5. apply the per-task and per-run token safety caps;
6. insert the reservation row and commit.
Any unexpected error denies the call (RESERVATION_UNAVAILABLE): fail closed.

Settlement records actual tokens and cost; if the provider reported no
usage (e.g. it failed), the full reservation is charged and the row is
flagged `usage_estimated`. Settling is idempotent (only `reserved` rows
change). Windows: hour = rolling 60 minutes; day and month = current UTC
calendar day / month; total = all time.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from src.config import get_settings
from src.llm import LLMBudgetExceededError, TokenUsage
from src.llm.metering import Reservation, UsageEstimate
from src.platform.services import audit

from .models import PERIODS, SCOPES, UsageBudget, UsageLedgerEntry

logger = logging.getLogger("buildsphere.usage")


@dataclass(frozen=True)
class UsageScope:
    organization_id: str
    project_id: str | None = None
    user_id: str | None = None
    run_id: str | None = None
    task_id: str | None = None
    attempt_number: int | None = None


def window_start(period: str, now: datetime) -> datetime | None:
    if period == "hour":
        return now - timedelta(hours=1)
    if period == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "total":
        return None
    raise ValueError(f"unknown period {period!r}")


def cost_micros(model: str, input_tokens: int, output_tokens: int, pricing: dict) -> int | None:
    rates = pricing.get(model)
    if not isinstance(rates, dict):
        return None
    try:
        return (
            int(
                (
                    input_tokens * int(rates["input_per_mtok_micros"])
                    + output_tokens * int(rates["output_per_mtok_micros"])
                )
                / 1_000_000
            )
            + 1
        )  # round up: never under-count
    except (KeyError, TypeError, ValueError):
        return None


def _scope_filter(budget: UsageBudget):
    entry = UsageLedgerEntry
    if budget.scope_type == "organization":
        return entry.organization_id == budget.scope_id
    if budget.scope_type == "project":
        return entry.project_id == budget.scope_id
    if budget.scope_type == "member":
        org_id, _, user_id = budget.scope_id.partition(":")
        return (entry.organization_id == org_id) & (entry.user_id == user_id)
    if budget.scope_type == "run":
        return entry.run_id == budget.scope_id
    return entry.task_id == budget.scope_id


_TOKENS = case(
    (
        UsageLedgerEntry.status == "reserved",
        UsageLedgerEntry.reserved_input_tokens + UsageLedgerEntry.reserved_output_tokens,
    ),
    else_=func.coalesce(UsageLedgerEntry.input_tokens, 0) + func.coalesce(UsageLedgerEntry.output_tokens, 0),
)
_COST = case(
    (UsageLedgerEntry.status == "reserved", func.coalesce(UsageLedgerEntry.reserved_cost_micros, 0)),
    else_=func.coalesce(UsageLedgerEntry.cost_micros, UsageLedgerEntry.reserved_cost_micros, 0),
)
_COUNTED = UsageLedgerEntry.status.in_(("reserved", "settled"))


def consumption(db: Session, criterion, since: datetime | None) -> tuple[int, int, int]:
    stmt = select(func.count(), func.coalesce(func.sum(_TOKENS), 0), func.coalesce(func.sum(_COST), 0)).where(
        criterion, _COUNTED
    )
    if since is not None:
        stmt = stmt.where(UsageLedgerEntry.started_at >= since)
    requests, tokens, cost = db.execute(stmt).one()
    return int(requests), int(tokens), int(cost)


class LedgerMeter:
    """Implements src.llm.metering.UsageMeter against the database."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        scope: UsageScope,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        task_token_cap: int | None = None,
    ):
        self.session_factory = session_factory
        self.scope = scope
        self.clock = clock
        self.settings = get_settings()
        # A caller-specific cap (e.g. an agent definition's token budget) can only tighten the global one.
        global_cap = self.settings.llm_task_max_tokens
        self.task_token_cap = min(global_cap, task_token_cap) if task_token_cap is not None else global_cap

    def _applicable(self, db: Session) -> list[UsageBudget]:
        s = self.scope
        pairs = [("organization", s.organization_id)]
        if s.project_id:
            pairs.append(("project", s.project_id))
        if s.user_id:
            pairs.append(("member", f"{s.organization_id}:{s.user_id}"))
        if s.run_id:
            pairs.append(("run", s.run_id))
        if s.task_id:
            pairs.append(("task", s.task_id))
        # Only this tenant's budgets, and only the scopes that apply (indexed lookups).
        rows = db.execute(
            select(UsageBudget).where(
                UsageBudget.organization_id == s.organization_id,
                UsageBudget.enabled.is_(True),
                UsageBudget.scope_id.in_([scope_id for _, scope_id in pairs]),
            )
        ).scalars()
        wanted = set(pairs)
        return sorted((b for b in rows if (b.scope_type, b.scope_id) in wanted), key=lambda b: b.id)

    def reserve(self, estimate: UsageEstimate) -> Reservation:
        db = self.session_factory()
        try:
            return self._reserve(db, estimate)
        except LLMBudgetExceededError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            logger.exception("Usage reservation failed; denying the provider call")
            raise LLMBudgetExceededError("usage reservation is unavailable", code="RESERVATION_UNAVAILABLE") from None
        finally:
            db.close()

    def _reserve(self, db: Session, estimate: UsageEstimate) -> Reservation:
        now = self.clock()
        enforce = self.settings.llm_budget_policy == "enforce"
        tokens = estimate.input_tokens + estimate.output_tokens
        reserved_cost = cost_micros(
            estimate.model, estimate.input_tokens, estimate.output_tokens, self.settings.llm_pricing
        )
        budgets = self._applicable(db)
        if enforce and not any(b.scope_type == "organization" for b in budgets):
            raise LLMBudgetExceededError(
                "No usage budget is configured for this organization.", code="NO_BUDGET_CONFIGURED"
            )
        for budget in budgets:  # lock in id order
            db.execute(
                update(UsageBudget).where(UsageBudget.id == budget.id).values(lock_version=UsageBudget.lock_version + 1)
            )
        if enforce:
            for budget in budgets:
                db.refresh(budget)
                requests, used_tokens, used_cost = consumption(
                    db, _scope_filter(budget), window_start(budget.period, now)
                )
                if budget.limit_requests is not None and requests + 1 > budget.limit_requests:
                    raise LLMBudgetExceededError(f"{budget.scope_type} {budget.period} request budget exhausted")
                if budget.limit_tokens is not None and used_tokens + tokens > budget.limit_tokens:
                    raise LLMBudgetExceededError(f"{budget.scope_type} {budget.period} token budget exhausted")
                if budget.limit_cost_micros is not None:
                    if reserved_cost is None:
                        raise LLMBudgetExceededError(
                            f"Pricing for model {estimate.model!r} is not configured, so the cost budget "
                            "cannot be enforced.",
                            code="PROVIDER_COST_UNKNOWN",
                        )
                    if used_cost + reserved_cost > budget.limit_cost_micros:
                        raise LLMBudgetExceededError(f"{budget.scope_type} {budget.period} cost budget exhausted")
        s = self.scope
        if s.task_id:
            _, used, _ = consumption(db, UsageLedgerEntry.task_id == s.task_id, None)
            if used + tokens > self.task_token_cap:
                raise LLMBudgetExceededError("task token cap reached", code="TASK_TOKEN_CAP")
        if s.run_id:
            _, used, _ = consumption(db, UsageLedgerEntry.run_id == s.run_id, None)
            if used + tokens > self.settings.llm_run_max_tokens:
                raise LLMBudgetExceededError("run token cap reached", code="RUN_TOKEN_CAP")
        entry = UsageLedgerEntry(
            organization_id=s.organization_id,
            project_id=s.project_id,
            user_id=s.user_id,
            run_id=s.run_id,
            task_id=s.task_id,
            attempt_number=s.attempt_number,
            provider=estimate.provider,
            model=estimate.model,
            status="reserved",
            reserved_input_tokens=estimate.input_tokens,
            reserved_output_tokens=estimate.output_tokens,
            reserved_cost_micros=reserved_cost,
            started_at=now,
        )
        db.add(entry)
        db.commit()
        return Reservation(id=entry.id, estimate=estimate)

    def settle(
        self, reservation: Reservation, *, outcome: str, usage: TokenUsage | None, failure_category: str | None
    ) -> None:
        est = reservation.estimate
        known = usage is not None and (usage.prompt_tokens is not None or usage.completion_tokens is not None)
        input_tokens = (usage.prompt_tokens or 0) if known and usage else est.input_tokens
        output_tokens = (usage.completion_tokens or 0) if known and usage else est.output_tokens
        cost = cost_micros(est.model, input_tokens, output_tokens, self.settings.llm_pricing)
        db = self.session_factory()
        try:
            result = db.execute(
                update(UsageLedgerEntry)
                .where(UsageLedgerEntry.id == reservation.id, UsageLedgerEntry.status == "reserved")
                .values(
                    status="settled",
                    outcome=outcome,
                    failure_category=failure_category,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_micros=cost,
                    cost_known=cost is not None,
                    usage_estimated=not known,
                    completed_at=self.clock(),
                )
            )
            db.commit()
            if result.rowcount != 1:
                logger.warning("Ignoring duplicate settlement of reservation %s", reservation.id)
        finally:
            db.close()


def reconcile_stale_reservations(db: Session, *, older_than_seconds: int, now: datetime | None = None) -> int:
    """
    Settles reservations left `reserved` by a crashed or killed process (ADR-008 sweep, Phase 12).

    They are charged at their full reserved size (`usage_estimated`, outcome `abandoned`), never released: a
    provider call may have happened before the crash, so releasing them would let usage bypass the budget.
    Idempotent (only `reserved` rows change) and safe to run concurrently with live settlements, which always win
    for rows younger than the threshold.
    """
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(seconds=older_than_seconds)
    result = db.execute(
        update(UsageLedgerEntry)
        .where(UsageLedgerEntry.status == "reserved", UsageLedgerEntry.started_at < cutoff)
        .values(
            status="settled",
            outcome="abandoned",
            failure_category="RESERVATION_ABANDONED",
            input_tokens=UsageLedgerEntry.reserved_input_tokens,
            output_tokens=UsageLedgerEntry.reserved_output_tokens,
            cost_micros=UsageLedgerEntry.reserved_cost_micros,
            cost_known=UsageLedgerEntry.reserved_cost_micros.is_not(None),
            usage_estimated=True,
            completed_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    count = int(result.rowcount or 0)
    if count:
        logger.warning("Settled %d abandoned usage reservation(s) at their reserved size", count)
    return count


def organization_usage(db: Session, organization_id: str, *, since: datetime | None = None) -> dict:
    """Organization-level totals, separating provider-reported usage from estimates and known from unknown cost."""
    q = select(
        func.count(),
        func.coalesce(func.sum(UsageLedgerEntry.input_tokens), 0),
        func.coalesce(func.sum(UsageLedgerEntry.output_tokens), 0),
        func.coalesce(
            func.sum(case((UsageLedgerEntry.cost_known.is_(True), UsageLedgerEntry.cost_micros), else_=0)), 0
        ),
        func.coalesce(func.sum(case((UsageLedgerEntry.usage_estimated.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageLedgerEntry.cost_known.is_(False), 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageLedgerEntry.status == "reserved", 1), else_=0)), 0),
    ).where(UsageLedgerEntry.organization_id == organization_id)
    if since is not None:
        q = q.where(UsageLedgerEntry.started_at >= since)
    attempts, tin, tout, cost, estimated, unknown_cost, pending = db.execute(q).one()
    per_project = db.execute(
        select(
            UsageLedgerEntry.project_id,
            func.count(),
            func.coalesce(
                func.sum(
                    func.coalesce(UsageLedgerEntry.input_tokens, 0) + func.coalesce(UsageLedgerEntry.output_tokens, 0)
                ),
                0,
            ),
        )
        .where(UsageLedgerEntry.organization_id == organization_id)
        .group_by(UsageLedgerEntry.project_id)
    ).all()
    return {
        "provider_attempts": int(attempts),
        "input_tokens": int(tin),
        "output_tokens": int(tout),
        "known_cost_micros": int(cost),
        "attempts_with_estimated_usage": int(estimated),
        "attempts_with_unknown_cost": int(unknown_cost),
        "pending_reservations": int(pending),
        "cost_basis": "Cost is computed from configured LLM_PRICING; it is an estimate, not a provider invoice. "
        "Attempts with unknown pricing are counted but contribute no cost.",
        "projects": [{"project_id": p, "provider_attempts": int(n), "tokens": int(t)} for p, n, t in per_project],
    }


# ── Budget administration and visibility ───────────────────────────────────


def upsert_budget(
    db: Session,
    *,
    organization_id: str,
    scope_type: str,
    scope_id: str,
    period: str,
    limit_requests: int | None,
    limit_tokens: int | None,
    limit_cost_micros: int | None,
    enabled: bool,
    actor_id: str,
) -> UsageBudget:
    if scope_type not in SCOPES or period not in PERIODS:
        raise ValueError("invalid scope or period")
    budget = db.execute(
        select(UsageBudget).where(
            UsageBudget.scope_type == scope_type, UsageBudget.scope_id == scope_id, UsageBudget.period == period
        )
    ).scalar_one_or_none()
    if budget is None:
        budget = UsageBudget(
            organization_id=organization_id, scope_type=scope_type, scope_id=scope_id, period=period, lock_version=0
        )
        db.add(budget)
    budget.limit_requests, budget.limit_tokens, budget.limit_cost_micros = (
        limit_requests,
        limit_tokens,
        limit_cost_micros,
    )
    budget.enabled, budget.updated_by = enabled, actor_id
    db.flush()
    audit.record(
        db,
        action="usage.budget.updated",
        resource_type="usage_budget",
        resource_id=budget.id,
        organization_id=organization_id,
        user_id=actor_id,
        metadata={
            "scope_type": scope_type,
            "period": period,
            "enabled": enabled,
            "limit_requests": limit_requests,
            "limit_tokens": limit_tokens,
            "limit_cost_micros": limit_cost_micros,
        },
    )
    db.commit()
    db.refresh(budget)
    return budget


def list_budgets(
    db: Session, organization_id: str, *, scope_type: str | None = None, scope_id: str | None = None
) -> list[UsageBudget]:
    stmt = select(UsageBudget).where(UsageBudget.organization_id == organization_id)
    if scope_type:
        stmt = stmt.where(UsageBudget.scope_type == scope_type)
    if scope_id:
        stmt = stmt.where(UsageBudget.scope_id == scope_id)
    return list(db.execute(stmt.order_by(UsageBudget.scope_type, UsageBudget.period)).scalars())


def project_usage(db: Session, project_id: str, *, limit: int, offset: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    criterion = UsageLedgerEntry.project_id == project_id
    summary = {}
    for period in PERIODS:
        requests, tokens, cost = consumption(db, criterion, window_start(period, now))
        summary[period] = {"requests": requests, "tokens": tokens, "cost_micros": cost}
    unknown = db.execute(
        select(func.count()).where(criterion, _COUNTED, UsageLedgerEntry.cost_known.is_(False))
    ).scalar_one()
    base = select(UsageLedgerEntry).where(criterion)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    entries = db.execute(base.order_by(UsageLedgerEntry.started_at.desc()).limit(limit).offset(offset)).scalars()
    return {
        "summary": summary,
        "entries_with_unknown_cost": unknown,
        "total": total,
        "limit": limit,
        "offset": offset,
        "entries": list(entries),
    }


def task_usage(db: Session, task_id: str) -> dict[str, int]:
    """Totals for one task across all attempts (pending reservations at reserved size)."""
    requests, tokens, cost = consumption(db, UsageLedgerEntry.task_id == task_id, None)
    failed = db.execute(
        select(func.count()).where(UsageLedgerEntry.task_id == task_id, UsageLedgerEntry.outcome == "failed")
    ).scalar_one()
    return {"requests": requests, "tokens": tokens, "cost_micros": cost, "failed_requests": int(failed)}
