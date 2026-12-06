"""
bench_run@1 (Phase 12): a BuildSphere Bench run executed by Boom (no second engine).

    evaluate ─> report

`evaluate` works through the run's pinned task set with checkpointing (each result is inserted once; a retried
attempt continues where the previous one stopped), stops on cancellation, honours the run's time limit and token
budget, and re-verifies every task's content hash before using it. Evaluators never execute benchmark code in the
worker: source in tasks is parsed by static analyzers only. `report` builds the immutable JSON and Markdown report
artifacts. The run is owned by Bench: cancellation goes through the Bench API, which also updates the run record.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy.orm import Session

from src.boom.engine import GateDecision, TaskContext, TaskFailure, TaskOutcome, TaskSpec, WorkflowDefinition
from src.boom.engine.models import Task, WorkflowRun

from . import service
from .models import BenchRun

WORKFLOW = service.WORKFLOW


class _Base:
    version = 1
    mode: Literal["worker", "gate"] = "worker"

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    @staticmethod
    def _bench_id(ctx: TaskContext) -> str:
        bench_id = (ctx.run_input or {}).get("bench_run_id")
        if not bench_id:
            raise TaskFailure("RUN_INPUT_MISSING", "The run has no bench_run_id.", retryable=False)
        return bench_id


class EvaluateHandler(_Base):
    task_type = "bench.evaluate"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        from src.platform.observability import bind

        bench_id = self._bench_id(ctx)
        bind(bench_run_id=bench_id)
        try:
            out = service.execute(ctx.db, bench_id, ctx)
        except service.BenchError as exc:
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        return TaskOutcome.succeeded(**out)


class ReportHandler(_Base):
    task_type = "bench.report"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        return TaskOutcome.succeeded(**service.finalize(ctx.db, self._bench_id(ctx), ctx))


def bench_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        WORKFLOW,
        1,
        (
            TaskSpec(
                "evaluate",
                "bench.evaluate",
                max_attempts=3,
                attempt_timeout_seconds=1800,
                total_timeout_seconds=4 * 3600 + 600,
                retry_base_seconds=5.0,
                retry_cap_seconds=60.0,
            ),
            TaskSpec(
                "report",
                "bench.report",
                depends_on=(("evaluate", "succeeded"),),
                max_attempts=3,
                attempt_timeout_seconds=120,
                total_timeout_seconds=600,
            ),
        ),
        description="BuildSphere Bench: evaluate a pinned task set, then build the immutable report.",
    )


def _finished(session_factory: Callable[[], Session]) -> Callable[[Session, Any], None]:
    def hook(db: Session, run: Any) -> None:
        if getattr(run, "workflow_type", None) != WORKFLOW:
            return
        bench_id = (run.input or {}).get("bench_run_id")
        row = db.get(BenchRun, bench_id) if bench_id else None
        if row is None or row.status in ("completed", "cancelled"):
            return
        if run.status in ("failed", "cancelled"):
            row.status = run.status
            row.failure_code = (
                (run.error_code or "CANCELLED")[:60] if run.status == "failed" or run.error_code else "CANCELLED"
            )
            row.completed_at = datetime.now(UTC)

    return hook


def register(registry: Any, session_factory: Callable[[], Session]) -> None:
    registry.register_handler(EvaluateHandler())
    registry.register_handler(ReportHandler())
    registry.register_workflow(bench_workflow())
    registry.set_workflow_owner(WORKFLOW, "bench")
    registry.add_run_finished_hook(_finished(session_factory))
