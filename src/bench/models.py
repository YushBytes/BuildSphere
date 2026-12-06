"""
BuildSphere Bench records (Phase 12, ADR-024).

- `BenchSuite` / `BenchTask`: a versioned dataset loaded from src/bench/datasets/<suite>-<version>.json. A suite
  version is immutable: its dataset, scoring configuration and every task are stored with SHA-256 hashes, and loading
  a changed file under an existing version is refused (a change needs a new version).
- `BenchRun`: one execution, pinned to the exact suite version, dataset hash, evaluator version, scoring hash, the
  BuildSphere commit and the provider configuration it ran with. Project-scoped (results are private to the
  organization).
- `BenchResult`: one task's outcome. Insert-only and unique per (run, task): a result is never overwritten, so a
  duplicate completion cannot change history.
"""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from src.platform.models.mixins import TimestampMixin, UUIDPKMixin


class BenchSuite(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "bench_suites"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_bench_suite_version"),)

    key: Mapped[str] = mapped_column(String(60), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # active | retired
    dataset_version: Mapped[str] = mapped_column(String(20), nullable=False)
    dataset_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    dataset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluator_version: Mapped[str] = mapped_column(String(40), nullable=False)
    scoring: Mapped[dict] = mapped_column(JSON, nullable=False)
    scoring_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    task_count: Mapped[int] = mapped_column(Integer, nullable=False)


class BenchTask(UUIDPKMixin, Base):
    __tablename__ = "bench_tasks"
    __table_args__ = (UniqueConstraint("suite_id", "key", name="uq_bench_task_key"),)

    suite_id: Mapped[str] = mapped_column(ForeignKey("bench_suites.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    evaluation_method: Mapped[str] = mapped_column(String(20), nullable=False)
    control: Mapped[str | None] = mapped_column(String(20), nullable=True)
    scripted_only: Mapped[bool] = mapped_column(nullable=False, default=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)  # input, expected, constraints, expected_artifacts
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(20), nullable=False)


class BenchRun(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "bench_runs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_bench_run_idempotency"),
        Index("ix_bench_runs_project_created", "project_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False)
    suite_id: Mapped[str] = mapped_column(ForeignKey("bench_suites.id"), nullable=False)
    suite_key: Mapped[str] = mapped_column(String(60), nullable=False)
    suite_version: Mapped[str] = mapped_column(String(20), nullable=False)
    dataset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluator_version: Mapped[str] = mapped_column(String(40), nullable=False)
    scoring_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    task_set_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    buildsphere_commit: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(20), nullable=False)  # scripted | configured
    provider_config: Mapped[dict] = mapped_column(JSON, nullable=False)
    execution_config: Mapped[dict] = mapped_column(JSON, nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # queued | running | completed | failed | cancelled
    boom_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totals: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    report_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    report_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True)


class BenchResult(UUIDPKMixin, Base):
    __tablename__ = "bench_results"
    __table_args__ = (UniqueConstraint("run_id", "task_key", name="uq_bench_result_task"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("bench_runs.id", ondelete="CASCADE"), nullable=False)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("bench_tasks.id"), nullable=True)  # None: task vanished
    task_key: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # passed | failed | error | integrity_failed | skipped
    score: Mapped[float] = mapped_column(Float, nullable=False)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False)
    failed_assertions: Mapped[list] = mapped_column(JSON, nullable=False)
    failure_category: Mapped[str | None] = mapped_column(String(60), nullable=True)
    task_content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    provider_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
