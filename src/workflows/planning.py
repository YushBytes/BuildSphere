"""Planning task: re-validate the approved snapshot at execution time, then store a deterministic plan."""

from typing import Literal

from sqlalchemy.orm import Session

from src.boom.engine import GateDecision, TaskContext, TaskFailure, TaskOutcome
from src.boom.engine.models import Task, WorkflowRun
from src.boom.planning import build_plan
from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence.contracts import canonical_bytes
from src.intelligence.service import IntelligenceService
from src.platform.artifacts import service as artifacts
from src.platform.models import Project


class PlanFromSnapshot:
    task_type = "boom.engineering_plan"
    version = 1
    mode: Literal["worker", "gate"] = "worker"

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:
        db = ctx.db
        project = db.get(Project, ctx.project_id)
        run = db.get(WorkflowRun, ctx.run_id)
        if project is None or run is None or run.spec_snapshot_version is None:
            raise TaskFailure("RUN_INPUT_MISSING", "The run has no bound specification snapshot.", retryable=False)
        try:
            accepted = accept_snapshot(
                IntelligenceService(db).snapshot_source(project),
                project_id=project.id,
                organization_id=project.organization_id,
                version=run.spec_snapshot_version,
            )
        except SpecificationRejected as exc:
            # Re-checked at execution: approval revoked, project changed or content tampered since creation.
            raise TaskFailure(f"SPEC_{exc.code}", str(exc)[:300], retryable=False) from None
        if accepted.snapshot.content_sha256 != run.spec_snapshot_sha256:
            raise TaskFailure(
                "SPEC_HASH_CHANGED", "The snapshot differs from the one bound to this run.", retryable=False
            )
        ctx.raise_if_cancelled()
        plan = build_plan(
            accepted.specification,
            snapshot_version=accepted.snapshot.version,
            snapshot_sha256=accepted.snapshot.content_sha256,
        )
        artifact = artifacts.register(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            artifact_type="engineering_plan",
            name="engineering-plan.json",
            data=canonical_bytes(plan),
            media_type="application/json",
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            attempt_number=ctx.attempt_number,
            metadata={"specification_version": accepted.snapshot.version, "plan_sha256": plan["plan_sha256"]},
            created_by=ctx.created_by,
        )
        db.commit()
        return TaskOutcome.succeeded(
            artifact_id=artifact.id,
            artifact_sha256=artifact.sha256,
            plan_sha256=plan["plan_sha256"],
            summary=plan["summary"],
        )
