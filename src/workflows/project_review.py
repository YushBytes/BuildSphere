"""A composed, read-only repository review with bounded deterministic evidence.

Only registered checks can run. Selection is persisted in Boom input, and the
report is a fenced, hash-verified artifact. Repository code is never executed.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.boom.engine import Registry, TaskCancelled, TaskContext, TaskFailure, TaskOutcome, TaskSpec, WorkflowDefinition
from src.boom.engine import service as engine
from src.intelligence.contracts import canonical_bytes
from src.platform.artifacts import service as artifacts
from src.platform.models import Project, User
from src.platform.services import authorization
from src.project_intel.models import Finding, GraphEdge, GraphNode, ProjectAnalysis, RepositorySnapshot

WORKFLOW = "project_review"
CHECKS = ("inventory", "structure", "risks")


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: UUID
    checks: list[Literal["inventory", "structure", "risks"]] = Field(min_length=1, max_length=3)

    @field_validator("checks")
    @classmethod
    def unique_checks(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Choose each check once.")
        return sorted(value)


class ReviewHandler:
    version = 1
    mode: Literal["worker", "gate"] = "worker"

    def __init__(self, check: str):
        self.check = check
        self.task_type = f"review.{check}"

    def evaluate(self, db: Session, run, task):  # pragma: no cover — worker only
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:
        ctx.raise_if_cancelled()
        db = ctx.db
        project = db.get(Project, ctx.project_id)
        user = db.get(User, ctx.created_by) if ctx.created_by else None
        if project is None or user is None:
            raise TaskFailure("PROJECT_UNAVAILABLE", "Project or initiating user unavailable.")
        authorization.require_project_access(db, project_id=project.id, user=user)
        analysis = db.get(ProjectAnalysis, ctx.run_input["analysis_id"])
        if analysis is None or analysis.project_id != project.id or analysis.status != "ready":
            raise TaskFailure("ANALYSIS_UNAVAILABLE", "Completed analysis unavailable in this project.")
        snapshot = db.get(RepositorySnapshot, analysis.snapshot_id)
        if snapshot is None or snapshot.project_id != project.id or snapshot.status != "ready":
            raise TaskFailure("SNAPSHOT_UNAVAILABLE", "Verified snapshot unavailable in this project.")
        if self.check != "report" and self.check not in ctx.run_input["checks"]:
            return TaskOutcome.skipped("This check was not selected in the saved workflow.")
        if self.check == "inventory":
            return TaskOutcome.succeeded(
                snapshot_id=snapshot.id,
                manifest_sha256=snapshot.manifest_sha256,
                files=snapshot.file_count,
                bytes=snapshot.total_bytes,
                languages=snapshot.languages,
                skipped=snapshot.skipped,
            )
        if self.check == "structure":
            nodes = db.execute(
                select(GraphNode.kind, func.count())
                .where(GraphNode.analysis_id == analysis.id)
                .group_by(GraphNode.kind)
            ).all()
            edges = db.execute(
                select(GraphEdge.kind, func.count())
                .where(GraphEdge.analysis_id == analysis.id)
                .group_by(GraphEdge.kind)
            ).all()
            return TaskOutcome.succeeded(
                nodes_by_kind={k: n for k, n in nodes},
                edges_by_kind={k: n for k, n in edges},
                basis="static extraction",
            )
        if self.check == "risks":
            counts = db.execute(
                select(Finding.severity, func.count())
                .where(Finding.analysis_id == analysis.id)
                .group_by(Finding.severity)
            ).all()
            sample = db.execute(
                select(Finding.finding_id, Finding.rule, Finding.severity)
                .where(Finding.analysis_id == analysis.id)
                .order_by(Finding.finding_id)
                .limit(25)
            ).all()
            return TaskOutcome.succeeded(
                severity_counts={k: n for k, n in counts},
                sample=[{"id": i, "rule": r, "severity": s} for i, r, s in sample],
                sample_limit=25,
                basis="static indicators, not runtime verification",
            )
        report = {
            "schema": "buildsphere.project-review/1",
            "project_id": project.id,
            "analysis_id": analysis.id,
            "snapshot_id": snapshot.id,
            "manifest_sha256": snapshot.manifest_sha256,
            "analyzer_version": analysis.analyzer_version,
            "selected_checks": ctx.run_input["checks"],
            "evidence": {key: ctx.dependency_results.get(key) for key in ctx.run_input["checks"]},
            "limitations": [
                "Static analysis only. Repository code was not executed.",
                "No AI judgement, quality gate approval or deployment readiness is implied.",
                "Risk examples are capped at 25. Aggregate counts cover the selected analysis.",
            ],
        }
        ctx.raise_if_cancelled()
        if not engine.holds_lease(db, ctx.run_id, ctx.task_id, ctx.fencing_token):
            db.rollback()
            raise TaskCancelled()
        artifact = artifacts.register(
            db,
            organization_id=ctx.organization_id,
            project_id=project.id,
            artifact_type="project_review",
            name="project-review.json",
            data=canonical_bytes(report),
            media_type="application/json",
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            attempt_number=ctx.attempt_number,
            created_by=ctx.created_by,
            metadata={"analysis_id": analysis.id, "snapshot_id": snapshot.id},
        )
        db.commit()
        return TaskOutcome.succeeded(artifact_id=artifact.id, artifact_sha256=artifact.sha256, report=report)


def register(registry: Registry) -> None:
    for check in (*CHECKS, "report"):
        registry.register_handler(ReviewHandler(check))
    tasks = [TaskSpec(check, f"review.{check}", max_attempts=1, attempt_timeout_seconds=60) for check in CHECKS]
    tasks.append(
        TaskSpec(
            "report",
            "review.report",
            depends_on=tuple((c, "completed") for c in CHECKS),
            max_attempts=1,
            attempt_timeout_seconds=60,
        )
    )
    registry.register_workflow(WorkflowDefinition(WORKFLOW, 1, tuple(tasks), input_model=ReviewInput))
