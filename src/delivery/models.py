"""
Delivery Platform persistence (Phase 9, migration d1e2f3a4b5c6).

No table stores a credential or secret value: repository connections and secret
references hold *references* (e.g. `env:BUILDSPHERE_DEV_SECRET_X` in development);
values are resolved at use time through the credential boundary and never persisted.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


def _org() -> Mapped[str]:
    return mapped_column(ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False)


def _project() -> Mapped[str]:
    return mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)


def _user() -> Mapped[str | None]:
    return mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class DeliveryRepository(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_repositories"
    __table_args__ = (UniqueConstraint("project_id", "provider", "full_name", name="uq_delivery_repo"),)

    organization_id: Mapped[str] = _org()
    project_id: Mapped[str] = _project()
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # github | fake
    owner: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    full_name: Mapped[str] = mapped_column(String(201), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(200), nullable=False)
    private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider_repository_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    credential_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # active | revoked
    created_by: Mapped[str | None] = _user()


class DeliveryCase(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_cases"
    __table_args__ = (Index("ix_delivery_cases_project_created", "project_id", "created_at"),)

    organization_id: Mapped[str] = _org()
    project_id: Mapped[str] = _project()
    state: Mapped[str] = mapped_column(String(30), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)  # repository | release | deployment
    quality_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    gate_decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recovery_case_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    snapshot_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    repository_id: Mapped[str] = mapped_column(String(36), nullable=False)
    branch: Mapped[str] = mapped_column(String(200), nullable=False)
    branch_mode: Mapped[str] = mapped_column(String(10), nullable=False)
    base_head_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changeset: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    changeset_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    commit_message: Mapped[str] = mapped_column(Text, nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    eligibility: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    waiver: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    current_release_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    current_deployment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = _user()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeliveryEvent(UUIDPKMixin, Base):
    __tablename__ = "delivery_events"
    __table_args__ = (UniqueConstraint("case_id", "seq", name="uq_delivery_event_seq"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_state: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DeliveryApproval(UUIDPKMixin, Base):
    __tablename__ = "delivery_approvals"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)  # repository | release | deployment | rollback
    subject_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subject_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidation_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class DeliveryRelease(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_releases"
    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_delivery_release_version"),
        UniqueConstraint("identity", name="uq_delivery_release_identity"),
    )

    case_id: Mapped[str] = mapped_column(ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    identity: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # draft | building | ready | approved | published | failed | cancelled
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    build_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    build_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provenance: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    approved_by: Mapped[str | None] = _user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_by: Mapped[str | None] = _user()


class DeliveryTarget(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_targets"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_delivery_target_name"),)

    organization_id: Mapped[str] = _org()
    project_id: Mapped[str] = _project()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    allowed_hosts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    health_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_by: Mapped[str | None] = _user()


class DeliveryEnvironment(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_environments"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_delivery_environment_name"),)

    organization_id: Mapped[str] = _org()
    project_id: Mapped[str] = _project()
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    config_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False)
    deployers: Mapped[str] = mapped_column(String(10), nullable=False)
    rollback: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str | None] = _user()


class DeliverySecretRef(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_secret_refs"
    __table_args__ = (UniqueConstraint("environment_id", "name", name="uq_delivery_secret_ref"),)

    organization_id: Mapped[str] = _org()
    project_id: Mapped[str] = _project()
    environment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    locator: Mapped[str] = mapped_column(String(200), nullable=False)  # a reference, never a value
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[str | None] = _user()


class DeliveryDeployment(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "delivery_deployments"
    __table_args__ = (Index("ix_delivery_deployments_env_created", "environment_id", "created_at"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    release_id: Mapped[str] = mapped_column(String(36), nullable=False)
    environment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # deploy | rollback
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    plan: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    plan_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider_deployment_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status_detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    health: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    previous_deployment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    rollback_of_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = _user()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeliveryLink(UUIDPKMixin, Base):
    __tablename__ = "delivery_links"
    __table_args__ = (UniqueConstraint("run_id", "task_key", name="uq_delivery_link_task"),)

    case_id: Mapped[str] = mapped_column(ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    task_key: Mapped[str] = mapped_column(String(40), nullable=False)
    child_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    child_id: Mapped[str] = mapped_column(String(36), nullable=False)
    child_run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DeliveryReport(UUIDPKMixin, Base):
    __tablename__ = "delivery_reports"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    artifact_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DeliveryPolicyRecord(UUIDPKMixin, Base):
    __tablename__ = "delivery_policies"
    __table_args__ = (UniqueConstraint("project_id", "version", name="uq_delivery_policy_version"),)

    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = _project()
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
