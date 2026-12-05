"""Registry validation, centralized tool policy, task-scoped context, fake provider guard, decoupling."""

import ast
import os
from pathlib import Path

import pytest

from src.agents.context import SnapshotRef, build_context
from src.agents.contracts import Permission, ToolDefinition
from src.agents.policy import authorize_tool
from src.agents.registry import AgentRegistry, RegistryError, ToolRegistry, UnknownAgent
from src.workflows.agents import build_agent_registry

from .conftest import Counter, Empty, make_agent, make_agents, make_tools

ROOT = Path(__file__).resolve().parents[2]


def _ctx(definition, snapshot=None, tools=None):
    tools = tools or make_tools()
    return build_context(
        definition,
        tool_permissions={t.ref: t.permissions for t in tools.all()},
        execution_id="e",
        run_id="r",
        task_id="t",
        organization_id="o",
        project_id="p",
        attempt_number=1,
        fencing_token=1,
        created_by="u",
        validated_input={"a": 1},
        snapshot=snapshot,
        artifact_ids=frozenset(),
        deadline_at=None,
        should_stop=lambda: False,
    )


# ── Agent registry ──────────────────────────────────────────────────────────


def test_versions_are_explicit_and_the_latest_is_the_default():
    agents = make_agents(make_agent(version=2, description="v2"))
    assert agents.get("test_agent").version == 2 and agents.get("test_agent", 1).version == 1
    with pytest.raises(UnknownAgent):
        agents.get("test_agent", 3)
    with pytest.raises(UnknownAgent):
        agents.get("nobody")


def test_duplicate_registration_is_refused():
    agents = make_agents()
    with pytest.raises(RegistryError, match="already registered"):
        agents.register(make_agent())


@pytest.mark.parametrize(
    "overrides,message",
    [
        ({"agent_id": "Bad Id"}, "invalid agent id"),
        ({"version": 0}, "invalid agent id"),
        ({"permissions": frozenset({Permission.EXECUTE_COMMANDS})}, "unavailable"),
        (
            {
                "permissions": frozenset({Permission.NETWORK_ACCESS, Permission.READ_PROJECT_METADATA}),
                "tools": ("test.echo@1",),
            },
            "unavailable",
        ),
        ({"permissions": frozenset({Permission.CREDENTIALS_ACCESS}), "tools": ()}, "unavailable"),
        ({"max_steps": 0}, "max_steps"),
        ({"max_steps": 1000}, "max_steps"),
        ({"tools": ("test.echo",)}, "pin a version"),
        ({"tools": ("test.echo@9",)}, "unknown tool"),
        ({"tools": ("test.echo@1", "test.echo@1")}, "duplicate"),
        ({"permissions": frozenset({Permission.READ_PROJECT_METADATA}), "tools": ("test.mutate@1",)}, "lacks"),
        ({"system_instruction": "  "}, "system instruction"),
        ({"max_total_tokens": 0}, "positive"),
    ],
)
def test_invalid_agent_definitions_are_refused(overrides, message):
    agents = AgentRegistry(make_tools())
    with pytest.raises(RegistryError, match=message):
        agents.register(make_agent(**overrides))


@pytest.mark.parametrize(
    "kwargs,message",
    [
        ({"permissions": frozenset({Permission.EXECUTE_COMMANDS})}, "unavailable"),
        ({"permissions": frozenset({Permission.MODIFY_PROJECT_FILES})}, "unavailable"),
        ({"permissions": frozenset()}, "at least one permission"),
        ({"external_side_effects": True}, "external side effects"),
        ({"mutating": True}, "must require approval"),
        ({"timeout_seconds": 0}, "timeout"),
        ({"timeout_seconds": 3600}, "timeout"),
    ],
)
def test_unsafe_tools_are_refused(kwargs, message):
    values = {"permissions": frozenset({Permission.READ_PROJECT_METADATA})}
    values.update(kwargs)
    with pytest.raises(RegistryError, match=message):
        ToolRegistry().register(ToolDefinition("x.tool", 1, "d", Empty, Counter, handler=lambda c, v: v, **values))


def test_builtin_registry_is_valid_and_pins_tools():
    agents = build_agent_registry()
    ids = sorted(f"{a.agent_id}@{a.version}" for a in agents.list())
    assert ids == [
        "architecture_analyst@1",
        "engineering_planner@1",
        "quality_analyst@1",
        "release_analyst@1",
        "repair_planner@1",
        "repository_analyst@1",
        "requirements_analyst@1",
        "root_cause_analyst@1",
    ]
    for agent in agents.list():
        assert all("@" in ref for ref in agent.tools)
        assert not agent.permissions & {
            Permission.EXECUTE_COMMANDS,
            Permission.NETWORK_ACCESS,
            Permission.CREDENTIALS_ACCESS,
            Permission.MODIFY_PROJECT_FILES,
        }
    proposal = agents.tools.get("plan.propose_changes@1")
    assert proposal.requires_approval and proposal.mutating and not proposal.external_side_effects
    assert all(not t.requires_approval for t in agents.tools.all() if not t.mutating)


# ── Policy ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "tool,tool_input,outcome,code",
    [
        (None, {}, "deny", "TOOL_MISSING"),
        ("os.system", {}, "deny", "TOOL_UNKNOWN"),
        ("test.echo@7", {}, "deny", "TOOL_UNKNOWN"),
        ("test.echo", {"text": 1}, "deny", "TOOL_INPUT_INVALID"),
        ("test.echo", {"text": "x", "extra": 1}, "deny", "TOOL_INPUT_INVALID"),
        ("test.spec_only", {}, "deny", "TOOL_NOT_PERMITTED_FOR_TASK"),
        ("test.echo", {"text": "x"}, "allow", None),
        ("test.echo@1", {"text": "x"}, "allow", None),
        ("test.mutate", {}, "needs_approval", None),
    ],
)
def test_policy_decisions(tool, tool_input, outcome, code):
    definition, tools = make_agent(), make_tools()
    decision = authorize_tool(definition, _ctx(definition), tools, tool, tool_input)
    assert (decision.outcome, decision.code) == (outcome, code)


def test_tools_not_in_the_definition_are_refused_even_if_registered():
    definition = make_agent(tools=("test.echo@1",), permissions=frozenset({Permission.READ_PROJECT_METADATA}))
    decision = authorize_tool(definition, _ctx(definition), make_tools(), "test.failing", {})
    assert decision.code == "TOOL_NOT_ALLOWED"


def test_permissions_are_checked_in_code_against_the_task_context():
    definition, tools = make_agent(), make_tools()
    ctx = _ctx(definition)
    narrowed = type(ctx)(**{**ctx.__dict__, "permissions": frozenset({Permission.READ_PROJECT_METADATA})})
    decision = authorize_tool(definition, narrowed, tools, "test.mutate", {})
    assert decision.code == "PERMISSION_DENIED"


# ── Context ─────────────────────────────────────────────────────────────────


def test_context_is_task_scoped_read_only_and_secret_free():
    definition = make_agent()
    ctx = _ctx(definition)
    assert Permission.READ_SPECIFICATION not in ctx.permissions and "test.spec_only@1" not in ctx.permitted_tools
    with_snapshot = _ctx(definition, snapshot=SnapshotRef(1, "a" * 64))
    assert Permission.READ_SPECIFICATION in with_snapshot.permissions
    with pytest.raises(TypeError):
        ctx.input["a"] = 2  # type: ignore[index]
    with pytest.raises(AttributeError):
        ctx.project_id = "other"  # type: ignore[misc]
    rendered = repr(ctx)
    for secret in (os.environ.get("API_KEY"), os.environ.get("GEMINI_API_KEY")):
        assert secret and secret not in rendered
    assert not any(hasattr(ctx, name) for name in ("db", "settings", "session", "environ"))


# ── Fake provider guard ─────────────────────────────────────────────────────


def test_the_fake_provider_is_refused_in_production(monkeypatch):
    from src import config as config_module

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_BUDGET_POLICY", "enforce")
    config_module.get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="fake"):
            config_module.get_settings()
    finally:
        monkeypatch.undo()
        config_module.get_settings.cache_clear()


def test_the_fake_provider_is_deterministic():
    from src.llm.base import LLMRequest
    from src.llm.errors import LLMConfigurationError
    from src.llm.fake_provider import FakeProvider

    fake = FakeProvider({"a_agent": [{"action": "final", "output": {"x": 1}}]})
    req = LLMRequest(prompt="AGENT: a_agent@1\nSTEP: 3 of 5\n...")
    assert fake.complete(req).text == fake.complete(req).text == '{"action": "final", "output": {"x": 1}}'
    with pytest.raises(LLMConfigurationError):
        fake.complete(LLMRequest(prompt="TASK: requirements"))
    with pytest.raises(LLMConfigurationError):
        FakeProvider("not json")


# ── Decoupling and no execution primitives ──────────────────────────────────


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (a.name for a in node.names)


def test_dependency_direction():
    for package, forbidden in (
        ("src/boom", ("src.agents", "src.workflows")),
        ("src/intelligence", ("src.agents", "src.workflows")),
        (
            "src/agents",
            ("src.workflows", "src.intelligence.service", "src.intelligence.models", "src.intelligence.repository"),
        ),
    ):
        for path in (ROOT / package).rglob("*.py"):
            bad = [m for m in _imports(path) if m.startswith(forbidden)]
            assert not bad, (path, bad)


def test_no_shell_code_execution_or_dynamic_imports_in_the_runtime():
    for package in ("src/agents", "src/workflows"):
        for path in (ROOT / package).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            mods = set(_imports(path))
            assert not mods & {"subprocess", "importlib", "pickle", "socket", "requests", "httpx", "urllib"}, path
            tree = ast.parse(text)
            names = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            assert not names & {"eval", "exec", "compile", "__import__"}, path
