"""
Agent executions as Boom tasks (Phase 4, ADR-013).

Workflow `agent_execution@1` has one worker task, `agent.execute@1`. Boom
provides durability, leases, fencing, bounded retries with backoff,
deadlines, cancellation and ordered events; this handler assembles the
task-scoped context, a metered LLM client scoped to run/task/attempt (with
the agent's token budget as a reservation-time cap), and runs the agent.

- A tool call needing approval suspends the task (TaskSuspended): it waits in
  `waiting_approval` without holding a worker; the approval API releases it.
- Retryable failures (provider timeouts, rate limits) are retried by Boom;
  each retry resumes from the persisted action history, so completed model
  steps and tool calls are not repeated.
- Terminal failures are recorded on the execution with a safe error code.
"""

from collections.abc import Callable
from typing import Literal

from sqlalchemy.orm import Session

from src.agents.builtin import BUILTIN_AGENTS
from src.agents.context import SnapshotRef, build_context
from src.agents.contracts import AgentError
from src.agents.engine import AgentRuntime
from src.agents.models import AgentExecution
from src.agents.registry import AgentRegistry, ToolRegistry, UnknownAgent
from src.agents.sanitize import sha256_json
from src.agents.store import ExecutionStore, LeaseLost
from src.boom.engine import (
    GateDecision,
    TaskCancelled,
    TaskContext,
    TaskFailure,
    TaskOutcome,
    TaskSpec,
    WorkflowDefinition,
)
from src.boom.engine.models import Task, WorkflowRun
from src.config import get_settings
from src.intelligence.contracts import canonical_bytes
from src.llm import LLMClient, LLMError
from src.llm.metering import MeteredLLMClient
from src.llm.retry import RetryPolicy
from src.platform.artifacts import service as artifacts
from src.platform.usage.service import LedgerMeter, UsageScope

from .agent_tools import build_tool_registry
from .llm_errors import task_failure_for

AGENT_WORKFLOW = "agent_execution"


def agent_execution_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        AGENT_WORKFLOW,
        1,
        (
            TaskSpec(
                "agent",
                "agent.execute",
                max_attempts=3,
                attempt_timeout_seconds=900,
                total_timeout_seconds=3600,
                retry_base_seconds=5.0,
                retry_cap_seconds=60.0,
            ),
        ),
    )


def execution_input(
    agent_id: str, version: int, agent_input: dict, artifact_ids: list[str], snapshot_version: int | None
) -> dict:
    """Deterministic run input: the idempotency hash covers exactly what was requested."""
    return {
        "agent_id": agent_id,
        "agent_version": version,
        "input": agent_input,
        "artifact_ids": sorted(artifact_ids),
        "snapshot_version": snapshot_version,
    }


def ensure_execution(db: Session, run: WorkflowRun) -> AgentExecution:
    """The execution record for a run, created from the run input if the API crashed before writing it."""
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    row = db.execute(select(AgentExecution).where(AgentExecution.run_id == run.id)).scalar_one_or_none()
    if row is not None:
        return row
    spec = dict(run.input or {})
    row = AgentExecution(
        organization_id=run.organization_id,
        project_id=run.project_id,
        run_id=run.id,
        agent_id=spec["agent_id"],
        agent_version=int(spec["agent_version"]),
        status="queued",
        input=spec["input"],
        input_sha256=sha256_json(spec["input"]),
        artifact_ids=spec.get("artifact_ids") or [],
        snapshot_version=run.spec_snapshot_version,
        snapshot_sha256=run.spec_snapshot_sha256,
        steps_used=0,
        created_by=run.created_by,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # created concurrently
        db.rollback()
        row = db.execute(select(AgentExecution).where(AgentExecution.run_id == run.id)).scalar_one()
    return row


def build_agent_registry(tools: ToolRegistry | None = None) -> AgentRegistry:
    registry = AgentRegistry(tools or build_tool_registry())
    for agent in BUILTIN_AGENTS:
        registry.register(agent)
    return registry


class AgentTaskHandler:
    task_type = "agent.execute"
    version = 1
    mode: Literal["worker", "gate"] = "worker"

    def __init__(
        self, agents: AgentRegistry, provider_factory: Callable[[], LLMClient], session_factory: Callable[[], Session]
    ):
        self.agents = agents
        self.provider_factory = provider_factory
        self.session_factory = session_factory

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:
        db = ctx.db
        run = db.get(WorkflowRun, ctx.run_id)
        if run is None:
            raise TaskFailure("EXECUTION_NOT_FOUND", "The agent execution record is missing.", retryable=False)
        execution = ensure_execution(db, run)
        execution_id = execution.id
        if execution.project_id != ctx.project_id:
            raise TaskFailure("EXECUTION_NOT_FOUND", "The agent execution record is missing.", retryable=False)
        try:
            definition = self.agents.get(execution.agent_id, execution.agent_version)
        except UnknownAgent:
            raise TaskFailure("AGENT_UNKNOWN", "The agent version is no longer registered.", retryable=False) from None
        validated = definition.input_model.model_validate(execution.input).model_dump(mode="json")
        snapshot = (
            SnapshotRef(run.spec_snapshot_version, run.spec_snapshot_sha256)
            if run.spec_snapshot_version is not None and run.spec_snapshot_sha256
            else None
        )
        agent_ctx = build_context(
            definition,
            tool_permissions={t.ref: t.permissions for t in self.agents.tools.all()},
            execution_id=execution.id,
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            organization_id=ctx.organization_id,
            project_id=ctx.project_id,
            attempt_number=ctx.attempt_number,
            fencing_token=ctx.fencing_token,
            created_by=ctx.created_by,
            validated_input=validated,
            snapshot=snapshot,
            artifact_ids=frozenset(execution.artifact_ids or []),
            deadline_at=ctx.deadline_at,
            should_stop=ctx.should_stop,
        )
        db.rollback()  # no transaction is held while the agent runs
        store = ExecutionStore(self.session_factory)
        runtime = AgentRuntime(
            self.agents.tools,
            store,
            self.session_factory,
            approval_ttl_seconds=get_settings().agent_approval_ttl_seconds,
        )
        llm = MeteredLLMClient(
            self.provider_factory(),
            LedgerMeter(
                self.session_factory,
                UsageScope(
                    organization_id=ctx.organization_id,
                    project_id=ctx.project_id,
                    user_id=ctx.created_by,
                    run_id=ctx.run_id,
                    task_id=ctx.task_id,
                    attempt_number=ctx.attempt_number,
                ),
                task_token_cap=definition.max_total_tokens,
            ),
            retry_policy=RetryPolicy(max_attempts=1),  # Boom owns retries: never nested, always metered
            should_stop=ctx.should_stop,
            deadline=ctx.deadline_at,
        )
        try:
            result = runtime.execute(definition, agent_ctx, llm)
        except LeaseLost:
            raise TaskCancelled() from None
        except AgentError as exc:
            self._record_failure(store, agent_ctx, exc.code, exc.message, terminal=not exc.retryable)
            raise TaskFailure(exc.code, exc.message, retryable=exc.retryable) from None
        except LLMError as exc:
            mapped = task_failure_for(exc, ctx)
            if isinstance(mapped, TaskFailure):
                self._record_failure(store, agent_ctx, mapped.code, str(mapped), terminal=not mapped.retryable)
            raise mapped from None

        def register(session: Session) -> str:
            document = {
                "schema": "buildsphere.agent-result/1",
                "execution_id": execution_id,
                "agent": definition.ref,
                "output": result.output,
            }
            row = artifacts.register(
                session,
                organization_id=agent_ctx.organization_id,
                project_id=agent_ctx.project_id,
                artifact_type="agent_result",
                name=f"agent-result-{execution_id}.json",
                data=canonical_bytes(document),
                media_type="application/json",
                run_id=agent_ctx.run_id,
                task_id=agent_ctx.task_id,
                attempt_number=agent_ctx.attempt_number,
                metadata={"agent": definition.ref, "execution_id": execution_id},
                created_by=agent_ctx.created_by,
            )
            return row.id

        try:
            artifact_id = store.finish(
                agent_ctx,
                status="succeeded",
                output=result.output,
                reason=result.completion_reason,
                register_result=register,
                extra={"agent": definition.ref},
            )
        except LeaseLost:
            raise TaskCancelled() from None
        return TaskOutcome.succeeded(
            execution_id=execution_id,
            agent=definition.ref,
            artifact_id=artifact_id,
            output_sha256=sha256_json(result.output),
            steps=result.steps_used,
        )

    @staticmethod
    def _record_failure(store: ExecutionStore, ctx, code: str, message: str, *, terminal: bool) -> None:
        if not terminal:
            return  # Boom will retry; the lifecycle stays with the task
        try:
            store.finish(ctx, status="failed", output=None, reason="error", error_code=code, error_message=message)
        except LeaseLost:
            pass
