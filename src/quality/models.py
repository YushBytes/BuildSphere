"""
Quality Guardian persistence (Phase 7, migration b9c0d1e2f3a4).

- quality_runs: one verification of one immutable input (frozen verification
  workspace + revision hash), its resolved profile, plan and approval binding.
  Orchestration stays in Boom (one run per quality run).
- quality_checks: one row per check of a run (status, reason, tool, metrics,
  the sandbox job that produced its evidence, if any).
- quality_findings: evidence-backed findings of a run (stable fingerprint).
- quality_finding_states: per-project lifecycle of a fingerprint (first/last
  seen, suppression / accepted risk with reason and actor).
- quality_evidence: evidence records pointing at hashed artifacts.
- quality_gate_decisions: every gate decision (automatic and re-evaluations).
- quality_reports: JSON and Markdown report artifacts.
- quality_policies: versioned, admin-managed project policies
  (architecture policy, profile overrides).
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin

RUN_STATES = ("queued", "running", "awaiting_approval", "completed", "failed", "cancelled")
TERMINAL_RUN_STATES = frozenset({"completed", "failed", "cancelled"})


class QualityRun(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "quality_runs"
    __table_args__ = (Index("ix_quality_runs_project_created", "project_id", "created_at"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(30), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    resolved_profile: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    guardian_version: Mapped[str] = mapped_column(String(20), nullable=False)
    input_kind: Mapped[str] = mapped_column(String(20), nullable=False)  # snapshot | workspace
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False)
    source_workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verification_workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    input_identity: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    baseline_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    plan: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    plan_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approval_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    approved_plan_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 8 (migration c0d1e2f3a4b5): who/what authorized the plan, and an optional delegation from an approved
    # recovery proposal (bound to the repaired revision, profile and curated harness hashes).
    approval_source: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approval_delegation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    gate_outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    environment: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    resources: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QualityCheck(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "quality_checks"
    __table_args__ = (UniqueConstraint("quality_run_id", "check_id", name="uq_quality_check_run_check"),)

    quality_run_id: Mapped[str] = mapped_column(
        ForeignKey("quality_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    check_id: Mapped[str] = mapped_column(String(40), nullable=False)
    family: Mapped[str] = mapped_column(String(30), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzer_version: Mapped[str] = mapped_column(String(20), nullable=False)
    tool: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sandbox_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sandbox_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class QualityFinding(UUIDPKMixin, Base):
    __tablename__ = "quality_findings"
    __table_args__ = (
        UniqueConstraint("quality_run_id", "fingerprint", name="uq_quality_finding_run_fp"),
        Index("ix_quality_findings_project_fp", "project_id", "fingerprint"),
        Index("ix_quality_findings_run_severity", "quality_run_id", "severity"),
    )

    quality_run_id: Mapped[str] = mapped_column(ForeignKey("quality_runs.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    check_id: Mapped[str] = mapped_column(String(40), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(24), nullable=False)
    rule: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    confidence: Mapped[str] = mapped_column(String(10), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    line_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evidence_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QualityFindingState(Base):
    __tablename__ = "quality_finding_states"

    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(24), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    check_id: Mapped[str] = mapped_column(String(40), nullable=False)
    rule: Mapped[str] = mapped_column(String(80), nullable=False)
    first_seen_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    suppression: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QualityEvidence(UUIDPKMixin, Base):
    __tablename__ = "quality_evidence"

    quality_run_id: Mapped[str] = mapped_column(
        ForeignKey("quality_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    check_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QualityGateDecision(UUIDPKMixin, Base):
    __tablename__ = "quality_gate_decisions"

    quality_run_id: Mapped[str] = mapped_column(
        ForeignKey("quality_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)  # automatic | re_evaluation | rejected
    decision: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QualityReport(UUIDPKMixin, Base):
    __tablename__ = "quality_reports"

    quality_run_id: Mapped[str] = mapped_column(
        ForeignKey("quality_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)  # json | markdown
    artifact_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    gate_decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QualityPolicy(UUIDPKMixin, Base):
    __tablename__ = "quality_policies"
    __table_args__ = (UniqueConstraint("project_id", "kind", "version", name="uq_quality_policy_version"),)

    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # architecture | profile_override
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
