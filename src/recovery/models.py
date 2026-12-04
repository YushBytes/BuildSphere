"""
Recovery Engine persistence (Phase 8, migration c0d1e2f3a4b5).

- recovery_cases: one attempt to resolve one engineering problem; durable state, immutable baseline
  (base workspace + revision hash), effective policy, classification and diagnosis.
- recovery_case_events: every state change (from, to, actor, reason): the audited history.
- recovery_proposals: versioned repair proposals (structured patch, hashes, risk, plans, proposal hash).
- recovery_approvals: approval decisions bound to an exact proposal hash; invalidations are recorded.
- recovery_attempts: one application of an approved proposal (repair workspace, sandbox job, repaired
  revision, verification quality run, comparison, outcome, rollback).
- recovery_links: child runs (agent executions, sandbox jobs, quality runs) a workflow step waits for.
- recovery_reports: JSON/Markdown report artifacts.
- recovery_policies: versioned, admin-managed project policies.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class RecoveryCase(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "recovery_cases"
    __table_args__ = (Index("ix_recovery_cases_project_created", "project_id", "created_at"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    state: Mapped[str] = mapped_column(String(30), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    origin: Mapped[str] = mapped_column(String(20), nullable=False)  # quality | manual
    quality_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    target_finding_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    target_check_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    target_fingerprints: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False)
    base_workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    base_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    current_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    classification: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    diagnosis: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    context_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    current_proposal_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposals_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryCaseEvent(UUIDPKMixin, Base):
    __tablename__ = "recovery_case_events"
    __table_args__ = (UniqueConstraint("case_id", "seq", name="uq_recovery_event_seq"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_state: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryProposal(UUIDPKMixin, Base):
    __tablename__ = "recovery_proposals"
    __table_args__ = (UniqueConstraint("case_id", "revision", name="uq_recovery_proposal_revision"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    # ready | rejected | approved | applied | superseded | stale | prohibited
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    generated_by: Mapped[str] = mapped_column(String(80), nullable=False)  # deterministic:<rule> | agent:<exec id>
    base_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    files: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    patch: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    patch_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    risk: Mapped[str] = mapped_column(String(20), nullable=False)
    risk_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    apply_plan: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    verification_plan: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    proposal_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryApproval(UUIDPKMixin, Base):
    __tablename__ = "recovery_approvals"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # approved | rejected
    proposal_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    acknowledged_high_risk: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidation_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class RecoveryAttempt(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "recovery_attempts"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    approval_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    repair_workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    apply_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    repaired_revision_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_quality_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    comparison: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    rollback: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryLink(UUIDPKMixin, Base):
    __tablename__ = "recovery_links"
    __table_args__ = (UniqueConstraint("run_id", "task_key", name="uq_recovery_link_task"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    task_key: Mapped[str] = mapped_column(String(40), nullable=False)
    child_kind: Mapped[str] = mapped_column(String(20), nullable=False)  # agent | sandbox | quality
    child_id: Mapped[str] = mapped_column(String(36), nullable=False)
    child_run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryReport(UUIDPKMixin, Base):
    __tablename__ = "recovery_reports"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("recovery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # analysis | repair | rollback | decision
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    artifact_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryPolicyRecord(UUIDPKMixin, Base):
    __tablename__ = "recovery_policies"
    __table_args__ = (UniqueConstraint("project_id", "version", name="uq_recovery_policy_version"),)

    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
