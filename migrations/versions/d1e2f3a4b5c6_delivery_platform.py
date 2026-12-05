"""Delivery Platform: repositories, cases, events, approvals, releases, targets, environments, secret references,
deployments, links, reports, policies

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5
Create Date: 2026-12-05

Additive. No column stores a credential or secret value (references only).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1e2f3a4b5c6"
down_revision: str | None = "c0d1e2f3a4b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _id() -> sa.Column:
    return sa.Column("id", sa.String(), primary_key=True)


def _org() -> sa.Column:
    return sa.Column("organization_id", sa.String(), sa.ForeignKey("platform_organizations.id", ondelete="CASCADE"),
                     nullable=False)


def _project() -> sa.Column:
    return sa.Column("project_id", sa.String(), sa.ForeignKey("platform_projects.id", ondelete="CASCADE"),
                     nullable=False)


def _user(name: str = "created_by") -> sa.Column:
    return sa.Column(name, sa.String(), sa.ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


def _case() -> sa.Column:
    return sa.Column("case_id", sa.String(), sa.ForeignKey("delivery_cases.id", ondelete="CASCADE"), nullable=False)


def _s(name: str, length: int, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(length=length), nullable=nullable)


def _stamps() -> list[sa.Column]:
    return [_ts("created_at", False), _ts("updated_at", False)]


def upgrade() -> None:
    op.create_table(
        "delivery_repositories", _id(), _org(), _project(), _s("provider", 20), _s("owner", 100), _s("name", 100),
        _s("full_name", 201), _s("default_branch", 200), sa.Column("private", sa.Boolean(), nullable=False),
        _s("provider_repository_id", 64, True), _s("credential_ref", 200, True), _s("status", 20), _user(),
        *_stamps(), sa.UniqueConstraint("project_id", "provider", "full_name", name="uq_delivery_repo"),
    )
    op.create_table(
        "delivery_cases", _id(), _org(), _project(), _s("state", 30),
        sa.Column("state_version", sa.Integer(), nullable=False), _s("stage", 20), _s("quality_run_id", 36),
        _s("gate_decision_id", 36, True), _s("recovery_case_id", 36, True), _s("snapshot_id", 36),
        _s("revision_sha256", 64), _s("manifest_artifact_id", 36, True), _s("repository_id", 36), _s("branch", 200),
        _s("branch_mode", 10), _s("base_head_sha", 64, True), sa.Column("changeset", sa.JSON(), nullable=False),
        _s("changeset_sha256", 64, True), sa.Column("commit_message", sa.Text(), nullable=False),
        _s("commit_sha", 64, True), _ts("pushed_at"), sa.Column("eligibility", sa.JSON(), nullable=False),
        sa.Column("waiver", sa.JSON(), nullable=False), sa.Column("policy", sa.JSON(), nullable=False),
        _s("policy_version", 40), _s("current_release_id", 36, True), _s("current_deployment_id", 36, True),
        _s("outcome", 30, True), _s("failure_code", 60, True), sa.Column("failure_message", sa.Text(), nullable=True),
        _s("validation_run_id", 36, True), _user(), _ts("completed_at"), *_stamps(),
    )
    op.create_index("ix_delivery_cases_project_created", "delivery_cases", ["project_id", "created_at"])
    op.create_table(
        "delivery_events", _id(), _case(), _s("project_id", 36), sa.Column("seq", sa.Integer(), nullable=False),
        _s("from_state", 30, True), _s("to_state", 30), _s("actor", 80), _s("reason", 500),
        sa.Column("details", sa.JSON(), nullable=False), _ts("created_at", False),
        sa.UniqueConstraint("case_id", "seq", name="uq_delivery_event_seq"),
    )
    op.create_table(
        "delivery_approvals", _id(), _case(), _s("project_id", 36), _s("stage", 20), _s("subject_id", 36, True),
        _s("subject_sha256", 64), _s("decision", 20), sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(), sa.ForeignKey("platform_users.id", ondelete="CASCADE"), nullable=False),
        _ts("created_at", False), _ts("invalidated_at"), _s("invalidation_reason", 300, True),
    )
    op.create_index("ix_delivery_approvals_case_id", "delivery_approvals", ["case_id"])
    op.create_table(
        "delivery_releases", _id(), _case(), _s("organization_id", 36), _s("project_id", 36), _s("identity", 64),
        _s("version", 64), _s("commit_sha", 64), _s("revision_sha256", 64), _s("quality_run_id", 36), _s("state", 20),
        sa.Column("notes", sa.Text(), nullable=False), _s("build_run_id", 36, True), _s("build_job_id", 36, True),
        _s("artifact_id", 36, True), _s("artifact_sha256", 64, True), sa.Column("provenance", sa.JSON(), nullable=False),
        _user("approved_by"), _ts("approved_at"), _s("published_ref", 300, True), _s("failure_code", 60, True),
        _user(), *_stamps(),
        sa.UniqueConstraint("project_id", "version", name="uq_delivery_release_version"),
        sa.UniqueConstraint("identity", name="uq_delivery_release_identity"),
    )
    op.create_table(
        "delivery_targets", _id(), _org(), _project(), _s("name", 80), _s("provider", 20),
        sa.Column("config", sa.JSON(), nullable=False), sa.Column("allowed_hosts", sa.JSON(), nullable=False),
        _s("health_url", 500, True), _s("status", 20), _user(), *_stamps(),
        sa.UniqueConstraint("project_id", "name", name="uq_delivery_target_name"),
    )
    op.create_table(
        "delivery_environments", _id(), _org(), _project(), _s("name", 40), _s("kind", 20), _s("target_id", 36),
        _s("config_ref", 200, True), sa.Column("requires_approval", sa.Boolean(), nullable=False), _s("deployers", 10),
        _s("rollback", 40), _user(), *_stamps(),
        sa.UniqueConstraint("project_id", "name", name="uq_delivery_environment_name"),
    )
    op.create_table(
        "delivery_secret_refs", _id(), _org(), _project(), _s("environment_id", 36), _s("name", 80), _s("purpose", 20),
        _s("provider", 20), _s("locator", 200), _ts("last_accessed_at"),
        sa.Column("access_count", sa.Integer(), nullable=False), _user(), *_stamps(),
        sa.UniqueConstraint("environment_id", "name", name="uq_delivery_secret_ref"),
    )
    op.create_table(
        "delivery_deployments", _id(), _case(), _s("organization_id", 36), _s("project_id", 36), _s("release_id", 36),
        _s("environment_id", 36), _s("target_id", 36), _s("kind", 20), _s("state", 20),
        sa.Column("plan", sa.JSON(), nullable=False), _s("plan_sha256", 64), _s("artifact_sha256", 64),
        _s("run_id", 36, True), _s("provider_deployment_id", 120, True), _s("url", 500, True),
        sa.Column("status_detail", sa.JSON(), nullable=False), sa.Column("health", sa.JSON(), nullable=False),
        _s("previous_deployment_id", 36, True), _s("rollback_of_id", 36, True), _s("approval_id", 36, True), _user(),
        _ts("completed_at"), *_stamps(),
    )
    op.create_index("ix_delivery_deployments_env_created", "delivery_deployments", ["environment_id", "created_at"])
    op.create_table(
        "delivery_links", _id(), _case(), _s("project_id", 36), _s("run_id", 36), _s("task_key", 40),
        _s("child_kind", 20), _s("child_id", 36), _s("child_run_id", 36), _ts("created_at", False),
        sa.UniqueConstraint("run_id", "task_key", name="uq_delivery_link_task"),
    )
    op.create_index("ix_delivery_links_child_run_id", "delivery_links", ["child_run_id"])
    op.create_table(
        "delivery_reports", _id(), _case(), _s("project_id", 36), _s("kind", 20), _s("format", 10),
        _s("artifact_id", 36), _s("sha256", 64), _ts("created_at", False),
    )
    op.create_index("ix_delivery_reports_case_id", "delivery_reports", ["case_id"])
    op.create_table(
        "delivery_policies", _id(), _s("organization_id", 36), _project(),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("document", sa.JSON(), nullable=False),
        _s("document_sha256", 64), _user(), _ts("created_at", False),
        sa.UniqueConstraint("project_id", "version", name="uq_delivery_policy_version"),
    )


def downgrade() -> None:
    for table in ("delivery_policies", "delivery_reports", "delivery_links", "delivery_deployments",
                  "delivery_secret_refs", "delivery_environments", "delivery_targets", "delivery_releases",
                  "delivery_approvals", "delivery_events", "delivery_cases", "delivery_repositories"):
        op.drop_table(table)
