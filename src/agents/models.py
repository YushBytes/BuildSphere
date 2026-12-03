"""
Agent Runtime persistence (Phase 4, migration e6f7a8b9c0d1).

Boom owns lifecycle (runs, tasks, attempts, leases, events). These tables
hold only what Boom cannot: the agent-level result, the ordered action
history (decisions and tool calls — never reasoning text or raw provider
output) and approval requests bound to one exact operation.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class AgentExecution(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "agent_executions"
    __table_args__ = (Index("ix_agent_executions_project_created", "project_id", "created_at"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False)
    # queued | running | awaiting_approval | succeeded | failed (terminal agent outcomes are recorded here;
    # Boom task state is authoritative for the lifecycle in between)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    input: Mapped[dict] = mapped_column(JSON, nullable=False)
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    snapshot_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    completion_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    steps_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentAction(UUIDPKMixin, Base):
    __tablename__ = "agent_actions"
    __table_args__ = (UniqueConstraint("execution_id", "seq", name="uq_agent_action_seq"),)

    execution_id: Mapped[str] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    # tool_call | final | invalid_response
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    tool_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Sanitized and size-bounded.
    input: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    input_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    observation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # requested | denied | awaiting_approval | executed | failed | rejected | accepted | invalid
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AgentApproval(UUIDPKMixin, Base):
    __tablename__ = "agent_approvals"
    __table_args__ = (
        UniqueConstraint("action_id", name="uq_agent_approval_action"),
        Index("ix_agent_approvals_project_status", "project_id", "status"),
    )

    execution_id: Mapped[str] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action_id: Mapped[str] = mapped_column(ForeignKey("agent_actions.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tool_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    # sha256 of the canonical {execution, seq, tool_ref, input}: the approval authorizes exactly this.
    operation_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # pending | approved | rejected | expired
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
