"""
LLM usage ledger and budgets (Phase 3, ADR-008).

One ledger row per provider ATTEMPT (retries and failures included):
reserved before the call, settled after it. Budgets limit requests, tokens
and/or cost per scope and period. Prompts, provider responses and secrets
are never stored here.
"""

from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin

SCOPES = ("organization", "project", "member", "run", "task")
PERIODS = ("hour", "day", "month", "total")


def _utcnow() -> datetime:
    return datetime.now(UTC)


class UsageBudget(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "usage_budgets"
    __table_args__ = (UniqueConstraint("scope_type", "scope_id", "period", name="uq_usage_budget_scope_period"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # organization | project | member (scope_id = "<org_id>:<user_id>") | run | task
    scope_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_id: Mapped[str] = mapped_column(String(80), nullable=False)
    period: Mapped[str] = mapped_column(String(10), nullable=False)
    # NULL = no limit on that dimension. An enabled budget with every limit NULL
    # is an explicit "unlimited" decision by an administrator.
    limit_requests: Mapped[int | None] = mapped_column(Integer, nullable=True)
    limit_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    limit_cost_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Incremented by every reservation that checks this budget: the row lock that serializes them.
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class UsageLedgerEntry(UUIDPKMixin, Base):
    __tablename__ = "usage_ledger"
    __table_args__ = (
        Index("ix_usage_ledger_org_started", "organization_id", "started_at"),
        Index("ix_usage_ledger_project_started", "project_id", "started_at"),
        Index("ix_usage_ledger_user_started", "user_id", "started_at"),
        Index("ix_usage_ledger_run", "run_id"),
        Index("ix_usage_ledger_task", "task_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attempt_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    # reserved -> settled | released
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)  # succeeded | failed
    failure_category: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reserved_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_cost_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_known: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # True when the provider reported no usage and the reservation was charged.
    usage_estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
