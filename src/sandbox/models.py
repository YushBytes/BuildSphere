"""
Assembly Sandbox persistence (Phase 6, migration a8b9c0d1e2f3).

- sandbox_workspaces / sandbox_workspace_files: a tenant-scoped, writable
  *copy* of an immutable Phase 5 snapshot (file rows point at verified,
  content-addressed blobs). The snapshot itself is never modified. The
  revision hash identifies the exact workspace content a job runs against.
- sandbox_jobs: one execution request: the immutable job spec and its hash,
  approval binding, runtime outcome, resource limits applied, artifacts and
  cleanup state. Lifecycle orchestration stays in Boom (one run per job).
- sandbox_slots: concurrency slots (unique per scope + slot) so per-org and
  per-project limits hold under concurrency on PostgreSQL and SQLite.
"""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin

JOB_STATES = (
    "queued",
    "preparing",
    "awaiting_approval",
    "running",
    "collecting",
    "completed",
    "failed",
    "cancelling",
    "cancelled",
    "expired",
    "cleanup_failed",
)
TERMINAL_JOB_STATES = frozenset({"completed", "failed", "cancelled", "expired", "cleanup_failed"})
_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"preparing", "cancelling", "cancelled", "failed"}),
    "preparing": frozenset({"awaiting_approval", "running", "failed", "cancelling", "cancelled"}),
    "awaiting_approval": frozenset({"running", "cancelled", "failed", "cancelling"}),
    "running": frozenset({"collecting", "failed", "expired", "cancelling", "cancelled", "running"}),
    "collecting": frozenset({"completed", "failed", "cleanup_failed"}),
    "cancelling": frozenset({"cancelled", "failed"}),
    "completed": frozenset({"cleanup_failed"}),
    "failed": frozenset({"cleanup_failed", "running", "preparing"}),  # running/preparing: explicit resume only
    "cancelled": frozenset({"cleanup_failed"}),
    "expired": frozenset({"cleanup_failed"}),
    "cleanup_failed": frozenset(),
}


class IllegalJobTransition(ValueError):
    pass


def transition(job: "SandboxJob", target: str) -> None:
    if target != job.status and target not in _TRANSITIONS.get(job.status, frozenset()):
        raise IllegalJobTransition(f"sandbox job {job.id}: {job.status} -> {target} is not allowed")
    job.status = target


class SandboxWorkspace(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "sandbox_workspaces"
    __table_args__ = (Index("ix_sandbox_workspaces_project_created", "project_id", "created_at"),)

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("pi_snapshots.id", ondelete="CASCADE"), nullable=False)
    source_manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # active | expired | cleaned
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class SandboxWorkspaceFile(Base):
    __tablename__ = "sandbox_workspace_files"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("sandbox_workspaces.id", ondelete="CASCADE"), primary_key=True)
    path: Mapped[str] = mapped_column(String(500), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    origin: Mapped[str] = mapped_column(String(20), nullable=False)  # snapshot | written
    revision: Mapped[int] = mapped_column(Integer, nullable=False)


class SandboxJob(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "sandbox_jobs"
    __table_args__ = (
        Index("ix_sandbox_jobs_project_created", "project_id", "created_at"),
        Index("ix_sandbox_jobs_status", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("sandbox_workspaces.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("boom_workflow_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # Immutable once created: the approval binds to spec_sha256 (canonical hash of `spec`).
    spec: Mapped[dict] = mapped_column(JSON, nullable=False)
    spec_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    workspace_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    image_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False)
    approval_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    approved_spec_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    backend: Mapped[str | None] = mapped_column(String(30), nullable=True)
    backend_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    runtime_profile: Mapped[str] = mapped_column(String(20), nullable=False)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resources: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    stdout_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    stderr_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    output_artifact_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    collection: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cleanup_status: Mapped[str] = mapped_column(String(20), nullable=False)  # pending | done | failed
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class SandboxSlot(Base):
    __tablename__ = "sandbox_slots"

    scope_type: Mapped[str] = mapped_column(String(20), primary_key=True)  # organization | project
    scope_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
