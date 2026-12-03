"""Fixtures for the Boom task engine: a scripted test registry and a controllable clock."""

import threading
from datetime import UTC, datetime, timedelta

import pytest

from src.boom.engine import GateDecision, Registry, TaskFailure, TaskOutcome, TaskSpec, WorkflowDefinition
from src.boom.engine.worker import TaskWorker
from src.platform.database import get_session_factory
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401


class Clock:
    def __init__(self):
        self.now = datetime.now(UTC)  # aligned with run creation, which uses real time
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            return self.now

    def advance(self, seconds: float):
        with self._lock:
            self.now += timedelta(seconds=seconds)


class ScriptedHandler:
    """Behavior per task key from `script`: list of actions consumed per attempt (last repeats)."""

    mode = "worker"

    def __init__(self, task_type="test.step", version=1):
        self.task_type, self.version = task_type, version
        self.script: dict[str, list] = {}
        self.calls: list[tuple[str, int]] = []
        self.lock = threading.Lock()

    def run(self, ctx):
        with self.lock:
            self.calls.append((ctx.task_key, ctx.attempt_number))
            queue = self.script.get(ctx.task_key, ["ok"])
            action = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(action):
            return action(ctx)
        if action == "ok":
            return TaskOutcome.succeeded(key=ctx.task_key, deps=sorted(ctx.dependency_results))
        if action == "skip":
            return TaskOutcome.skipped("not needed")
        if action == "retry":
            raise TaskFailure("TRANSIENT", "try again", retryable=True)
        if action == "fatal":
            raise TaskFailure("FATAL", "cannot continue", retryable=False)
        if action == "boom":
            raise RuntimeError("secret internal detail")
        raise AssertionError(action)

    def evaluate(self, session, run, task):  # pragma: no cover - worker handlers are not gates
        raise NotImplementedError


class Gate:
    task_type, version, mode = "test.gate", 1, "gate"

    def run(self, ctx):  # pragma: no cover
        raise NotImplementedError

    def evaluate(self, session, run, task):
        return GateDecision((run.input or {}).get("gate", "wait"), "test gate")


def diamond(**overrides) -> WorkflowDefinition:
    """a -> (b, c) -> d"""
    specs = {
        "a": TaskSpec("a", "test.step"),
        "b": TaskSpec("b", "test.step", depends_on=(("a", "succeeded"),)),
        "c": TaskSpec("c", "test.step", depends_on=(("a", "succeeded"),)),
        "d": TaskSpec("d", "test.step", depends_on=(("b", "succeeded"), ("c", "succeeded"))),
    }
    specs.update(overrides)
    return WorkflowDefinition("test.diamond", 1, tuple(specs.values()))


@pytest.fixture()
def clock():
    return Clock()


@pytest.fixture()
def handler():
    return ScriptedHandler()


@pytest.fixture()
def registry(handler):
    reg = Registry()
    reg.register_handler(handler)
    reg.register_handler(Gate())
    reg.register_workflow(diamond())
    return reg


@pytest.fixture()
def make_worker(registry, clock):
    def _make(worker_id="w1", lease_seconds=30):
        return TaskWorker(
            registry, get_session_factory(), worker_id=worker_id, lease_seconds=lease_seconds, clock=clock
        )

    return _make


def drain(worker, limit=50):
    """Runs the worker until nothing is claimable (or `limit` iterations)."""
    for _ in range(limit):
        if not worker.run_once():
            return
    raise AssertionError("worker did not drain")
