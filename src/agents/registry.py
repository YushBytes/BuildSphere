"""
Agent and tool registries (Phase 4). Definitions are code, registered at
startup and validated; nothing is resolved from client-supplied module or
function names. Versions are explicit: an agent pins exact tool versions,
and callers either pin an agent version or get the highest registered one.
"""

from collections.abc import Iterable

from pydantic import BaseModel

from .contracts import (
    UNAVAILABLE_PERMISSIONS,
    AgentDefinition,
    ToolDefinition,
    valid_identifier,
)

MAX_STEPS_LIMIT = 25
MAX_TOOL_TIMEOUT_SECONDS = 60.0


class RegistryError(ValueError):
    pass


class UnknownAgent(KeyError):
    pass


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if not valid_identifier(tool.tool_id) or tool.version < 1:
            raise RegistryError(f"invalid tool id or version: {tool.tool_id!r}@{tool.version}")
        if tool.ref in self._tools:
            raise RegistryError(f"tool {tool.ref} is already registered")
        if not tool.permissions:
            raise RegistryError(f"tool {tool.ref} must declare at least one permission")
        if tool.permissions & UNAVAILABLE_PERMISSIONS:
            raise RegistryError(f"tool {tool.ref} requires a permission that is unavailable in this phase")
        if tool.external_side_effects:
            raise RegistryError(f"tool {tool.ref}: tools with external side effects are not allowed")
        if tool.mutating and not tool.requires_approval:
            raise RegistryError(f"mutating tool {tool.ref} must require approval")
        if not 0 < tool.timeout_seconds <= MAX_TOOL_TIMEOUT_SECONDS:
            raise RegistryError(f"tool {tool.ref}: timeout must be in (0, {MAX_TOOL_TIMEOUT_SECONDS}]")
        for model in (tool.input_model, tool.output_model):
            if not (isinstance(model, type) and issubclass(model, BaseModel)):
                raise RegistryError(f"tool {tool.ref}: input/output must be Pydantic models")
        self._tools[tool.ref] = tool

    def get(self, ref: str) -> ToolDefinition:
        try:
            return self._tools[ref]
        except KeyError:
            raise RegistryError(f"unknown tool {ref!r}") from None

    def all(self) -> Iterable[ToolDefinition]:
        return self._tools.values()


class AgentRegistry:
    def __init__(self, tools: ToolRegistry) -> None:
        self.tools = tools
        self._agents: dict[tuple[str, int], AgentDefinition] = {}

    def register(self, agent: AgentDefinition) -> None:
        if not valid_identifier(agent.agent_id) or agent.version < 1:
            raise RegistryError(f"invalid agent id or version: {agent.agent_id!r}@{agent.version}")
        if (agent.agent_id, agent.version) in self._agents:
            raise RegistryError(f"agent {agent.ref} is already registered")
        if agent.permissions & UNAVAILABLE_PERMISSIONS:
            raise RegistryError(f"agent {agent.ref} declares a permission that is unavailable in this phase")
        if not 1 <= agent.max_steps <= MAX_STEPS_LIMIT:
            raise RegistryError(f"agent {agent.ref}: max_steps must be in [1, {MAX_STEPS_LIMIT}]")
        if agent.max_total_tokens < 1 or agent.timeout_seconds < 1:
            raise RegistryError(f"agent {agent.ref}: budgets and timeouts must be positive")
        if not agent.system_instruction.strip():
            raise RegistryError(f"agent {agent.ref}: system instruction is required")
        for model in (agent.input_model, agent.output_model):
            if not (isinstance(model, type) and issubclass(model, BaseModel)):
                raise RegistryError(f"agent {agent.ref}: input/output must be Pydantic models")
        if len(set(agent.tools)) != len(agent.tools):
            raise RegistryError(f"agent {agent.ref}: duplicate tool references")
        for ref in agent.tools:
            if "@" not in ref:
                raise RegistryError(f"agent {agent.ref}: tool {ref!r} must pin a version (tool_id@version)")
            tool = self.tools.get(ref)
            if not tool.permissions <= agent.permissions:
                raise RegistryError(f"agent {agent.ref}: lacks permissions required by {ref}")
        self._agents[(agent.agent_id, agent.version)] = agent

    def get(self, agent_id: str, version: int | None = None) -> AgentDefinition:
        if version is None:
            versions = [v for (a, v) in self._agents if a == agent_id]
            if not versions:
                raise UnknownAgent(agent_id)
            version = max(versions)
        try:
            return self._agents[(agent_id, version)]
        except KeyError:
            raise UnknownAgent(f"{agent_id}@{version}") from None

    def list(self) -> list[AgentDefinition]:
        return [self._agents[k] for k in sorted(self._agents)]
