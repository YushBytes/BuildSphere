"""Agent Runtime fixtures: scriptable fake models, test tools and agents, Boom-driven execution helpers."""

import re
import threading
import time
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from src.agents.contracts import AgentDefinition, Permission, ToolDefinition, ToolError
from src.agents.registry import AgentRegistry, ToolRegistry
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.llm.base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from src.platform.database import get_session_factory
from src.workflows.agents import AGENT_WORKFLOW, AgentTaskHandler, agent_execution_workflow, execution_input
from tests.intelligence.fixtures import ScriptedLLM
from tests.platform.conftest import client, db, organization, other_user, project, user  # noqa: F401

_AGENT = re.compile(r"^AGENT: ([a-z0-9_.]+)@\d+$", re.MULTILINE)
_STEP = re.compile(r"^STEP: (\d+) of \d+$", re.MULTILINE)


class ScriptedAgentLLM(LLMClient):
    """
    Answers agent steps by agent id and step number; entries may be dicts (JSON),
    strings, exceptions (raised) or callables(prompt). Falls back to an
    Intelligence ScriptedLLM for non-agent prompts. Records every prompt.
    """

    provider_name, model_name = "fake", "fake-agent-1"

    def __init__(self, scripts: dict[str, list[Any]] | None = None, intelligence: ScriptedLLM | None = None):
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.intelligence = intelligence or ScriptedLLM()
        self.calls: list[tuple[str, int]] = []
        self.prompts: list[str] = []
        self.system: list[str] = []
        self.lock = threading.Lock()

    def generate(self, prompt: str) -> str:
        return self.complete(LLMRequest(prompt=prompt)).text

    def complete(self, request: LLMRequest) -> LLMResponse:
        agent, step = _AGENT.search(request.prompt), _STEP.search(request.prompt)
        if agent is None:
            return self.intelligence.complete(request)
        with self.lock:
            n = int(step.group(1)) if step else 1
            self.calls.append((agent.group(1), n))
            self.prompts.append(request.prompt)
            self.system.append(request.system_instruction or "")
            queue = self.scripts.get(agent.group(1)) or [{"action": "final", "output": {}}]
            item = queue[min(n, len(queue)) - 1]
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            item = item(request.prompt)
        text = item if isinstance(item, str) else __import__("json").dumps(item)
        return LLMResponse(text=text, provider="fake", model="fake-agent-1", usage=TokenUsage(100, 20, 120))


# ── test tools and agents ───────────────────────────────────────────────────


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EchoIn(_Strict):
    text: str


class EchoOut(_Strict):
    echoed: str
    project_id: str


class Empty(_Strict):
    pass


class Counter(_Strict):
    count: int


class Answer(_Strict):
    answer: str


class TestState:
    def __init__(self):
        self.mutations = 0
        self.lock = threading.Lock()


STATE = TestState()


def echo(ctx, value):
    return EchoOut(echoed=value.text, project_id=ctx.agent.project_id)


def slow(ctx, value):
    time.sleep(1.0)
    return Counter(count=1)


def bad_output(ctx, value):
    return {"unexpected": True}


def failing(ctx, value):
    raise ToolError("TOOL_SAID_NO", "the tool refused")


def crashing(ctx, value):
    raise RuntimeError("internal secret detail")


def mutate(ctx, value):
    with STATE.lock:
        STATE.mutations += 1
        return Counter(count=STATE.mutations)


def make_tools() -> ToolRegistry:
    tools = ToolRegistry()
    read = frozenset({Permission.READ_PROJECT_METADATA})
    tools.register(ToolDefinition("test.echo", 1, "Echo text.", EchoIn, EchoOut, read, echo))
    tools.register(ToolDefinition("test.slow", 1, "Sleeps.", Empty, Counter, read, slow, timeout_seconds=0.2))
    tools.register(
        ToolDefinition(
            "test.sleepy",
            1,
            "Sleeps within its timeout.",
            Empty,
            Counter,
            read,
            lambda c, v: (time.sleep(1.2), Counter(count=1))[1],
            timeout_seconds=5,
        )
    )
    tools.register(ToolDefinition("test.bad_output", 1, "Bad output.", Empty, Counter, read, bad_output))
    tools.register(ToolDefinition("test.failing", 1, "Fails.", Empty, Counter, read, failing))
    tools.register(ToolDefinition("test.crashing", 1, "Crashes.", Empty, Counter, read, crashing))
    tools.register(
        ToolDefinition(
            "test.mutate",
            1,
            "Mutates (approval).",
            Empty,
            Counter,
            frozenset({Permission.WRITE_ARTIFACTS}),
            mutate,
            requires_approval=True,
            mutating=True,
        )
    )
    tools.register(
        ToolDefinition(
            "test.spec_only",
            1,
            "Needs a snapshot.",
            Empty,
            Counter,
            frozenset({Permission.READ_SPECIFICATION}),
            lambda c, v: Counter(count=0),
        )
    )
    return tools


def make_agent(**overrides) -> AgentDefinition:
    values = dict(
        agent_id="test_agent",
        version=1,
        description="Test agent.",
        capabilities=("test",),
        input_model=Empty,
        output_model=Answer,
        permissions=frozenset(
            {Permission.READ_PROJECT_METADATA, Permission.WRITE_ARTIFACTS, Permission.READ_SPECIFICATION}
        ),
        tools=(
            "test.echo@1",
            "test.slow@1",
            "test.sleepy@1",
            "test.bad_output@1",
            "test.failing@1",
            "test.crashing@1",
            "test.mutate@1",
            "test.spec_only@1",
        ),
        system_instruction="Test agent.",
        max_steps=6,
        timeout_seconds=60,
    )
    values.update(overrides)
    return AgentDefinition(**values)


def make_agents(*extra: AgentDefinition) -> AgentRegistry:
    agents = AgentRegistry(make_tools())
    agents.register(make_agent())
    for a in extra:
        agents.register(a)
    return agents


def call(tool: str, **tool_input) -> dict:
    return {"action": "tool_call", "tool": tool, "input": tool_input}


def final(**output) -> dict:
    return {"action": "final", "output": output}


@pytest.fixture(autouse=True)
def _reset_state():
    STATE.mutations = 0


@pytest.fixture()
def llm():
    return ScriptedAgentLLM()


@pytest.fixture()
def agents():
    return make_agents()


@pytest.fixture()
def boom(agents, llm):
    registry = Registry()
    registry.register_handler(AgentTaskHandler(agents, lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    return registry


def submit(
    session,
    registry,
    proj,
    actor,
    agent_id="test_agent",
    version=1,
    agent_input=None,
    artifact_ids=(),
    snapshot=None,
    key=None,
):
    run, _ = engine.create_run(
        session,
        registry,
        project_id=proj.id,
        organization_id=proj.organization_id,
        workflow_type=AGENT_WORKFLOW,
        run_input=execution_input(
            agent_id, version, agent_input or {}, list(artifact_ids), snapshot[1] if snapshot else None
        ),
        actor_id=actor.id,
        idempotency_key=key,
        snapshot=snapshot,
    )
    return run
