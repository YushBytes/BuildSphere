"""
Versioned task-handler and workflow registry.

Only handler objects registered here can run: a run's persisted
(task_type, task_version) is resolved through `get_handler`, never through
imports, getattr or client-supplied names. Workflow definitions are
validated when registered (unique keys, known dependencies, acyclic,
handlers present).
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel
from sqlalchemy.orm import Session

DependencyCondition = Literal["succeeded", "completed"]


class UnknownTaskType(KeyError):
    pass


class UnknownWorkflow(KeyError):
    pass


class InvalidWorkflow(ValueError):
    pass


class TaskFailure(Exception):
    """Raised by handlers. `retryable` failures are retried within the task's attempt budget and deadline."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(message)


class TaskCancelled(Exception):
    """Raised by `TaskContext.raise_if_cancelled()` when cancellation, lease loss or the attempt timeout is observed."""


class TaskSuspended(Exception):  # noqa: N818 — a control-flow signal, not an error
    """
    Raised by a worker handler that must wait for a person (e.g. an agent tool
    call that requires approval). The task moves to `waiting_approval`, its
    lease is released (no worker is occupied), and `release_suspended()` makes
    it claimable again. The handler must have persisted everything it needs to
    continue; it is simply run again.
    """

    def __init__(self, reason: str, still_waiting: Callable[[Session], bool] | None = None):
        super().__init__(reason)
        self.reason = reason[:300]
        # Evaluated under the run lock while suspending: if the decision already
        # arrived (False), the task is made claimable again instead of parked.
        self.still_waiting = still_waiting


@dataclass(frozen=True)
class TaskOutcome:
    status: Literal["succeeded", "skipped"]
    result: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None

    @classmethod
    def succeeded(cls, **result: Any) -> "TaskOutcome":
        return cls("succeeded", dict(result))

    @classmethod
    def skipped(cls, reason: str, **result: Any) -> "TaskOutcome":
        return cls("skipped", dict(result), reason)


@dataclass(frozen=True)
class GateDecision:
    """Gate tasks don't run on workers; when their dependencies are satisfied they decide to wait, pass or skip."""

    action: Literal["wait", "pass", "skip"]
    reason: str | None = None


@dataclass
class TaskContext:
    db: Session
    run_id: str
    task_id: str
    task_key: str
    project_id: str
    organization_id: str
    created_by: str | None
    attempt_number: int
    fencing_token: int
    input: dict[str, Any]
    run_input: dict[str, Any]
    dependency_results: dict[str, dict[str, Any] | None]
    deadline_at: datetime | None
    spec_snapshot_version: int | None = None
    cancelled: threading.Event = field(default_factory=threading.Event)
    lease_lost: threading.Event = field(default_factory=threading.Event)
    timed_out: threading.Event = field(default_factory=threading.Event)
    clock: Callable[[], datetime] | None = None

    def should_stop(self) -> bool:
        return self.cancelled.is_set() or self.lease_lost.is_set() or self.timed_out.is_set()

    def raise_if_cancelled(self) -> None:
        if self.should_stop():
            raise TaskCancelled("task stop requested")

    def remaining_seconds(self) -> float | None:
        if self.deadline_at is None or self.clock is None:
            return None
        return (self.deadline_at - self.clock()).total_seconds()


class TaskHandler(Protocol):
    task_type: str
    version: int
    mode: Literal["worker", "gate"]

    def run(self, ctx: TaskContext) -> TaskOutcome: ...

    def evaluate(self, db: Session, run: Any, task: Any) -> GateDecision: ...


@dataclass(frozen=True)
class TaskSpec:
    key: str
    task_type: str
    version: int = 1
    depends_on: tuple[tuple[str, DependencyCondition], ...] = ()
    max_attempts: int = 3
    attempt_timeout_seconds: int = 300
    total_timeout_seconds: int = 1800
    retry_base_seconds: float = 2.0
    retry_cap_seconds: float = 60.0
    input: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkflowDefinition:
    workflow_type: str
    version: int
    tasks: tuple[TaskSpec, ...]
    input_model: type[BaseModel] | None = None
    description: str = ""


class Registry:
    def __init__(self) -> None:
        self._handlers: dict[tuple[str, int], TaskHandler] = {}
        self._workflows: dict[tuple[str, int], WorkflowDefinition] = {}
        self._run_finished_hooks: list[Callable[[Session, Any], None]] = []
        self._owners: dict[str, str] = {}

    def set_workflow_owner(self, workflow_type: str, owner: str) -> None:
        """
        Marks a workflow as managed by a domain system (Phase 11). Such runs carry domain state (cases, jobs,
        quality runs) that only the owning system may change, so the generic run cancel/resume endpoints refuse
        them and point to the owner's own action, which also applies the owner's authorization.
        """
        self._owners[workflow_type] = owner

    def workflow_owner(self, workflow_type: str) -> str | None:
        return self._owners.get(workflow_type)

    def add_run_finished_hook(self, hook: Callable[[Session, Any], None]) -> None:
        """
        Registers a callback invoked (inside the engine's transaction, under the
        run lock) when a run reaches a terminal status. Hooks must not write to
        the database or raise: they may only schedule work for after the commit
        (e.g. waking a task that waits for this run). See ADR-016.
        """
        self._run_finished_hooks.append(hook)

    def run_finished_hooks(self) -> tuple[Callable[[Session, Any], None], ...]:
        return tuple(self._run_finished_hooks)

    def register_handler(self, handler: TaskHandler) -> None:
        key = (handler.task_type, handler.version)
        if key in self._handlers:
            raise InvalidWorkflow(f"handler {key} is already registered")
        if handler.mode not in ("worker", "gate"):
            raise InvalidWorkflow(f"handler {key} has invalid mode {handler.mode!r}")
        self._handlers[key] = handler

    def get_handler(self, task_type: str, version: int) -> TaskHandler:
        try:
            return self._handlers[(task_type, version)]
        except KeyError:
            raise UnknownTaskType(f"no handler registered for {task_type}@{version}") from None

    def register_workflow(self, definition: WorkflowDefinition) -> None:
        validate_workflow(definition, self)
        key = (definition.workflow_type, definition.version)
        if key in self._workflows:
            raise InvalidWorkflow(f"workflow {key} is already registered")
        self._workflows[key] = definition

    def get_workflow(self, workflow_type: str, version: int | None = None) -> WorkflowDefinition:
        if version is None:
            versions = [v for (t, v) in self._workflows if t == workflow_type]
            if not versions:
                raise UnknownWorkflow(workflow_type)
            version = max(versions)
        try:
            return self._workflows[(workflow_type, version)]
        except KeyError:
            raise UnknownWorkflow(f"{workflow_type}@{version}") from None


def validate_workflow(definition: WorkflowDefinition, registry: Registry) -> None:
    keys = [t.key for t in definition.tasks]
    if not keys:
        raise InvalidWorkflow("a workflow needs at least one task")
    if len(keys) != len(set(keys)):
        raise InvalidWorkflow("task keys must be unique")
    known = set(keys)
    for spec in definition.tasks:
        registry.get_handler(spec.task_type, spec.version)
        if spec.max_attempts < 1 or spec.attempt_timeout_seconds < 1 or spec.total_timeout_seconds < 1:
            raise InvalidWorkflow(f"task {spec.key}: attempts and timeouts must be positive")
        for dep, condition in spec.depends_on:
            if dep not in known:
                raise InvalidWorkflow(f"task {spec.key} depends on unknown task {dep}")
            if dep == spec.key:
                raise InvalidWorkflow(f"task {spec.key} depends on itself")
            if condition not in ("succeeded", "completed"):
                raise InvalidWorkflow(f"task {spec.key}: invalid dependency condition {condition!r}")
    # Kahn's algorithm: every task must be reachable in a topological order.
    remaining = {t.key: {d for d, _ in t.depends_on} for t in definition.tasks}
    ordered: list[str] = []
    while remaining:
        ready = sorted(k for k, deps in remaining.items() if not deps)
        if not ready:
            raise InvalidWorkflow(f"dependency cycle among: {', '.join(sorted(remaining))}")
        for k in ready:
            ordered.append(k)
            del remaining[k]
        for deps in remaining.values():
            deps.difference_update(ready)
