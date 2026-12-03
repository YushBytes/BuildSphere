"""
Centralized authorization for agent tool calls (Phase 4, ADR-013).

Security is enforced here in code, never by prompt instructions. A tool call
is executed only if every check passes, in this order:

1. the tool exists in the registry (unknown tools are always rejected);
2. the agent definition lists that exact tool version;
3. the input validates against the tool's input schema;
4. the task-scoped context permits the tool and holds every permission it needs;
5. approval: a tool that requires approval runs only with an approval bound
   to this exact operation (see approvals.operation_hash).
"""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from .context import AgentContext
from .contracts import UNAVAILABLE_PERMISSIONS, AgentDefinition, ToolDefinition
from .registry import ToolRegistry


@dataclass(frozen=True)
class ToolDecision:
    outcome: Literal["allow", "needs_approval", "deny"]
    code: str | None = None
    message: str | None = None
    tool: ToolDefinition | None = None
    parsed_input: BaseModel | None = None


def _deny(code: str, message: str, tool: ToolDefinition | None = None) -> ToolDecision:
    return ToolDecision("deny", code, message, tool)


def resolve_tool_ref(definition: AgentDefinition, requested: str) -> str | None:
    """Maps a requested name ("tool_id" or "tool_id@version") to the exact version the agent declares."""
    for ref in definition.tools:
        tool_id = ref.rsplit("@", 1)[0]
        if requested in (ref, tool_id):
            return ref
    return None


def authorize_tool(
    definition: AgentDefinition,
    context: AgentContext,
    tools: ToolRegistry,
    requested: str | None,
    tool_input: dict[str, Any] | None,
) -> ToolDecision:
    if not requested:
        return _deny("TOOL_MISSING", "The step requested a tool call without naming a tool.")
    known_ids = {t.tool_id for t in tools.all()} | {t.ref for t in tools.all()}
    if requested not in known_ids:
        return _deny("TOOL_UNKNOWN", f"Unknown tool {requested!r}.")
    ref = resolve_tool_ref(definition, requested)
    if ref is None:
        return _deny("TOOL_NOT_ALLOWED", f"Agent {definition.ref} is not allowed to use {requested!r}.")
    tool = tools.get(ref)
    try:
        parsed = tool.input_model.model_validate(tool_input or {})
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "input" for e in exc.errors()})[:10]
        return _deny("TOOL_INPUT_INVALID", f"Invalid input for {tool.ref}: {', '.join(fields)}", tool)
    if ref not in context.permitted_tools:
        return _deny("TOOL_NOT_PERMITTED_FOR_TASK", f"{tool.ref} is not permitted for this task.", tool)
    missing = tool.permissions - context.permissions
    if missing or tool.permissions & UNAVAILABLE_PERMISSIONS:
        names = ", ".join(sorted(p.value for p in (missing or tool.permissions & UNAVAILABLE_PERMISSIONS)))
        return _deny("PERMISSION_DENIED", f"{tool.ref} needs permissions not granted: {names}", tool)
    if tool.requires_approval:
        return ToolDecision("needs_approval", tool=tool, parsed_input=parsed)
    return ToolDecision("allow", tool=tool, parsed_input=parsed)
