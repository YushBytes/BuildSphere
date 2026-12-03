"""
Intelligence steps as Boom task handlers (composition layer).

Each step:
- skips when its artifact is already fresh (nothing to regenerate);
- otherwise generates through a MeteredLLMClient scoped to the run, task and
  attempt, which stops starting provider attempts once the task is
  cancelled, loses its lease or passes its deadline;
- passes `task_id`, so a re-executed attempt (at-least-once delivery)
  reuses the artifact an earlier attempt already stored instead of calling
  the provider again.

Errors map to TaskFailure codes; only transient ones are retryable, and
the engine bounds retries. Provider messages never reach task results.
"""

from collections.abc import Callable
from typing import Any, Literal

from sqlalchemy.orm import Session

from src.boom.engine import GateDecision, TaskCancelled, TaskContext, TaskFailure, TaskOutcome
from src.boom.engine.models import Task, WorkflowRun
from src.intelligence import repository as intelligence_repo
from src.intelligence.errors import IntelligenceOutputError, PreconditionFailed, VersionConflict
from src.intelligence.models import IntelligenceArtifact
from src.intelligence.service import IntelligenceService
from src.llm import LLMBudgetExceededError, LLMCancelledError, LLMClient, LLMError, get_provider
from src.llm.metering import MeteredLLMClient
from src.llm.retry import RetryPolicy
from src.platform.models import Project, User
from src.platform.usage.service import LedgerMeter, UsageScope

ProviderFactory = Callable[[], LLMClient]
_ARTIFACT_KIND = {"clarifications": "clarification_round", "specification_snapshot": "specification"}


def _project_and_actor(ctx: TaskContext) -> tuple[Project, User | None]:
    project = ctx.db.get(Project, ctx.project_id)
    if project is None:
        raise TaskFailure("PROJECT_NOT_FOUND", "The project no longer exists.", retryable=False)
    actor = ctx.db.get(User, ctx.created_by) if ctx.created_by else None
    return project, actor


class IntelligenceStep:
    """One Intelligence generation as a worker task (`intelligence.<kind>` v1)."""

    mode: Literal["worker", "gate"] = "worker"
    version = 1

    def __init__(self, kind: str, provider_factory: ProviderFactory, session_factory: Callable[[], Session]):
        self.kind = kind
        self.task_type = f"intelligence.{kind}"
        self.provider_factory = provider_factory
        self.session_factory = session_factory

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def _llm(self, ctx: TaskContext, project: Project) -> MeteredLLMClient:
        scope = UsageScope(
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=ctx.created_by,
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            attempt_number=ctx.attempt_number,
        )
        # One provider attempt per metered call here: the engine owns task-level retries
        # (with backoff, jitter and deadlines), so retries are never nested.
        return MeteredLLMClient(
            self.provider_factory(),
            LedgerMeter(self.session_factory, scope),
            retry_policy=RetryPolicy(max_attempts=1),
            should_stop=ctx.should_stop,
            deadline=ctx.deadline_at,
        )

    def _is_current(self, svc: IntelligenceService, project: Project) -> bool:
        if self.kind == "clarifications":
            return svc.clarification_round_current(project)
        if self.kind == "specification_snapshot":
            return False
        return svc.is_fresh(project, self.kind)

    def run(self, ctx: TaskContext) -> TaskOutcome:
        project, actor = _project_and_actor(ctx)
        svc = IntelligenceService(ctx.db, llm_factory=self.provider_factory)
        ctx.raise_if_cancelled()
        # An earlier attempt of THIS task may have stored its artifact before the worker died:
        # complete with that result (the generate_* call reuses it) rather than reporting "fresh".
        produced = intelligence_repo.artifact_by_producer(
            ctx.db, project.id, _ARTIFACT_KIND.get(self.kind, self.kind), ctx.task_id
        )
        if produced is None and self._is_current(svc, project):
            return TaskOutcome.skipped(f"{self.kind} is already current")
        try:
            return self._generate(ctx, svc, project, actor)
        except LLMBudgetExceededError as exc:
            raise TaskFailure(exc.code, "The usage budget does not allow this generation.", retryable=False) from None
        except LLMCancelledError:
            if ctx.cancelled.is_set():
                raise TaskCancelled() from None
            raise TaskFailure(
                "ATTEMPT_INTERRUPTED", "The attempt stopped before calling the provider.", retryable=True
            ) from None
        except LLMError as exc:
            raise TaskFailure(
                "PROVIDER_" + type(exc).__name__.removeprefix("LLM").removesuffix("Error").upper(),
                "The AI provider could not complete the request.",
                retryable=exc.retryable,
            ) from None
        except IntelligenceOutputError:
            raise TaskFailure("INVALID_AI_OUTPUT", "The AI output did not pass validation.", retryable=True) from None
        except VersionConflict:
            raise TaskFailure("VERSION_CONFLICT", "A concurrent change occurred.", retryable=True) from None
        except PreconditionFailed as exc:
            raise TaskFailure("PRECONDITION_FAILED", str(exc)[:300], retryable=False) from None

    def _generate(
        self, ctx: TaskContext, svc: IntelligenceService, project: Project, actor: User | None
    ) -> TaskOutcome:
        if self.kind == "specification_snapshot":
            row = svc.snapshot_specification(project, actor, task_id=ctx.task_id)
            return TaskOutcome.succeeded(**_snapshot_result(row))
        llm = self._llm(ctx, project)
        if self.kind == "clarifications":
            questions = svc.generate_clarifications(project, actor, llm=llm, task_id=ctx.task_id)
            return TaskOutcome.succeeded(
                kind="clarifications",
                question_ids=[q.key for q in questions],
                blocking_open=sum(1 for q in svc.list_clarifications(project, status="open") if q.blocks_architecture),
            )
        generate = {
            "requirements": svc.generate_requirements,
            "srs": svc.generate_srs,
            "feasibility": svc.generate_feasibility,
            "technology": svc.generate_technology,
            "architecture": svc.generate_architecture,
        }[self.kind]
        row = generate(project, actor, llm=llm, task_id=ctx.task_id)
        return TaskOutcome.succeeded(kind=self.kind, version=row.version, artifact_id=row.id)


def _snapshot_result(row: IntelligenceArtifact) -> dict[str, Any]:
    meta = row.meta or {}
    return {
        "kind": "specification",
        "version": row.version,
        "artifact_id": row.id,
        "content_sha256": row.content_sha256,
        "ready_for_planning": bool(meta.get("ready_for_planning")),
        "validation_status": meta.get("validation_status"),
    }


class SpecificationApprovalGate:
    """
    Waits for a person to approve the snapshot this run produced. Never
    approves on its own: it passes only if an approval already bound to that
    exact snapshot id and hash exists, and is skipped when the snapshot is
    not ready for planning (nothing to approve; the run completes and
    reports why).
    """

    task_type = "intelligence.specification_approval"
    version = 1
    mode: Literal["worker", "gate"] = "gate"

    def run(self, ctx: TaskContext) -> TaskOutcome:  # pragma: no cover - gates do not run on workers
        raise NotImplementedError

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:
        snap = snapshot_result(db, run)
        if snap is None or not snap.get("ready_for_planning"):
            return GateDecision("skip", "The specification is not ready for planning; resolve the reported issues.")
        row = db.get(IntelligenceArtifact, snap["artifact_id"])
        project = db.get(Project, run.project_id)
        if row is None or project is None:
            return GateDecision("skip", "The snapshot no longer exists.")
        approval = IntelligenceService(db).approval_for(row)
        if approval is not None and approval.decision == "approved" and approval.content_sha256 == row.content_sha256:
            return GateDecision("pass", "Already approved by a person.")
        return GateDecision("wait", "Waiting for a person to review and approve the specification snapshot.")


def snapshot_result(db: Session, run: WorkflowRun) -> dict[str, Any] | None:
    task = db.query(Task).filter(Task.run_id == run.id, Task.key == "snapshot").one_or_none()
    return dict(task.result) if task is not None and task.result else None


def default_provider_factory() -> LLMClient:
    return get_provider()
