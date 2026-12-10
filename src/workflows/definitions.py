"""
Workflow definitions and the process-wide Boom registry.

engineering_brief@1 (Track 1: "Engineering Brief You Can Trust")

    requirements ─> clarifications ─┬─> srs ──────────────┐
                                    ├─> feasibility ──────┤
                                    └─> technology ─> architecture ─┴─> snapshot ─> approval (gate)

Steps depend on "completed" (succeeded or skipped-because-fresh), so a
re-run only regenerates what is stale. The approval gate waits for a
person; it never approves by itself.

engineering_plan@1: one task that independently re-validates the approved
snapshot (src/boom/specification_intake.accept_snapshot) and stores a
deterministic plan artifact.
"""

from collections.abc import Callable
from typing import Any, Literal

from sqlalchemy.orm import Session

from src.agents.registry import AgentRegistry
from src.boom.engine import Registry, TaskSpec, WorkflowDefinition
from src.platform.database import get_session_factory

from . import copilot, delivery, local_explanation, project_intel, project_review, quality, recovery
from . import sandbox as sandbox_workflows
from .agents import AgentTaskHandler, agent_execution_workflow, build_agent_registry
from .intelligence import IntelligenceStep, ProviderFactory, SpecificationApprovalGate, default_provider_factory
from .planning import PlanFromSnapshot

BRIEF = "engineering_brief"
PLAN = "engineering_plan"


def _llm_step(key: str, kind: str, *after: str) -> TaskSpec:
    """An LLM-backed step: bounded attempts with backoff, per-attempt and total deadlines."""
    return TaskSpec(
        key,
        f"intelligence.{kind}",
        depends_on=_after(*after),
        max_attempts=3,
        attempt_timeout_seconds=240,
        total_timeout_seconds=1200,
        retry_base_seconds=5.0,
        retry_cap_seconds=60.0,
    )


def _after(*keys: str) -> tuple[tuple[str, Literal["succeeded", "completed"]], ...]:
    return tuple((k, "completed") for k in keys)


def engineering_brief() -> WorkflowDefinition:
    return WorkflowDefinition(
        BRIEF,
        1,
        (
            _llm_step("requirements", "requirements"),
            _llm_step("clarifications", "clarifications", "requirements"),
            _llm_step("srs", "srs", "clarifications"),
            _llm_step("feasibility", "feasibility", "clarifications"),
            _llm_step("technology", "technology", "clarifications"),
            _llm_step("architecture", "architecture", "technology"),
            TaskSpec(
                "snapshot",
                "intelligence.specification_snapshot",
                depends_on=_after("srs", "feasibility", "architecture"),
                max_attempts=3,
                attempt_timeout_seconds=60,
                total_timeout_seconds=300,
            ),
            TaskSpec("approval", "intelligence.specification_approval", depends_on=(("snapshot", "succeeded"),)),
        ),
    )


def engineering_plan() -> WorkflowDefinition:
    return WorkflowDefinition(
        PLAN,
        1,
        (
            TaskSpec(
                "plan", "boom.engineering_plan", max_attempts=3, attempt_timeout_seconds=60, total_timeout_seconds=300
            ),
        ),
    )


def build_registry(
    *,
    provider_factory: ProviderFactory = default_provider_factory,
    session_factory: Callable[[], Session] | None = None,
    agent_registry: AgentRegistry | None = None,
    github_factory: Callable[[], Any] | None = None,
    sandbox_backend_factory: Callable[[], Any] | None = None,
) -> Registry:
    def _lazy_session() -> Session:  # resolved per use: importing the app must not need a database
        return get_session_factory()()

    sessions = session_factory or _lazy_session
    registry = Registry()
    for kind in (
        "requirements",
        "clarifications",
        "srs",
        "feasibility",
        "technology",
        "architecture",
        "specification_snapshot",
    ):
        registry.register_handler(IntelligenceStep(kind, provider_factory, sessions))
    registry.register_handler(SpecificationApprovalGate())
    registry.register_handler(PlanFromSnapshot())
    registry.register_workflow(engineering_brief())
    registry.register_workflow(engineering_plan())
    registry.register_handler(AgentTaskHandler(agent_registry or build_agent_registry(), provider_factory, sessions))
    registry.register_workflow(agent_execution_workflow())
    project_intel.register(registry, sessions, github_factory)
    local_explanation.register(registry)
    copilot.register(registry, sessions)
    project_review.register(registry)
    sandbox_workflows.register(registry, sessions, sandbox_backend_factory)
    quality.register(registry, sessions)
    recovery.register(registry, sessions)
    delivery.register(registry, sessions)
    from src.bench import workflow as bench_workflow

    bench_workflow.register(registry, sessions)
    return registry
