"""
Agent Runtime contracts (Phase 4, ADR-013).

An agent is a bounded execution unit inside ONE Boom task: it alternates
model steps and authorized tool calls until it returns a schema-valid final
output, or a limit is hit. Boom owns scheduling, retries, leases and task
state; the runtime owns model interaction, tool policy and results.

Everything here is declarative and validated at registration time.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Permission(StrEnum):
    READ_PROJECT_METADATA = "project.metadata.read"
    READ_ARTIFACTS = "artifacts.read"
    READ_SPECIFICATION = "specification.read"
    READ_REPOSITORY_METADATA = "repository.metadata.read"
    WRITE_ARTIFACTS = "artifacts.write"
    # Phase 6: operations MEDIATED by the Assembly Sandbox (isolated workspace copies and containers).
    WORKSPACE_READ = "workspace.read"
    WORKSPACE_WRITE = "workspace.write"
    SANDBOX_EXECUTE = "sandbox.execute"
    # Phase 7: read-only access to deterministic Quality Guardian results.
    QUALITY_READ = "quality.read"
    # Phase 8: read-only access to one recovery case (baseline files in its change scope).
    RECOVERY_READ = "recovery.read"
    # Phase 9: read-only access to one delivery case (no secrets, no credential references).
    DELIVERY_READ = "delivery.read"
    # Declared so policy can name and refuse them; nothing in Phase 4 grants them.
    MODIFY_PROJECT_FILES = "project.files.modify"  # direct host file access: never granted (workspace.write)
    EXECUTE_COMMANDS = "commands.execute"  # direct host execution: never granted (sandbox.execute)
    NETWORK_ACCESS = "network.access"  # unavailable
    CREDENTIALS_ACCESS = "credentials.access"  # never available to agents


#: Permissions no agent or tool may hold in Phase 4. Registration refuses them.
UNAVAILABLE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.MODIFY_PROJECT_FILES,
        Permission.EXECUTE_COMMANDS,
        Permission.NETWORK_ACCESS,
        Permission.CREDENTIALS_ACCESS,
    }
)

_ID = re.compile(r"^[a-z][a-z0-9_.]{2,63}$")


def valid_identifier(value: str) -> bool:
    return bool(_ID.match(value))


class AgentError(Exception):
    """A classified, user-safe failure of an agent execution."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message[:300]
        self.retryable = retryable


class ToolError(Exception):
    """Raised by a tool for an expected, user-safe failure (shown to the model as an observation)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message[:300]


@dataclass(frozen=True)
class ToolDefinition:
    tool_id: str
    version: int
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    permissions: frozenset[Permission]
    handler: Callable[[Any, BaseModel], BaseModel | Mapping[str, Any]]
    requires_approval: bool = False
    mutating: bool = False
    external_side_effects: bool = False
    timeout_seconds: float = 10.0

    @property
    def ref(self) -> str:
        return f"{self.tool_id}@{self.version}"


@dataclass(frozen=True)
class ModelConfig:
    """Provider-neutral generation settings. The model itself is deployment configuration (LLM_PROVIDER/model)."""

    temperature: float = 0.2
    max_output_tokens: int = 4096


@dataclass(frozen=True)
class AgentDefinition:
    agent_id: str
    version: int
    description: str
    capabilities: tuple[str, ...]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    permissions: frozenset[Permission]
    tools: tuple[str, ...]  # "tool_id@version" — exact versions, never "latest"
    system_instruction: str
    snapshot: Literal["required", "optional", "none"] = "none"
    max_steps: int = 8
    max_total_tokens: int = 120_000
    timeout_seconds: int = 600
    model: ModelConfig = field(default_factory=ModelConfig)
    # Cross-field input rules: (validated input, snapshot bound?) -> problems
    check_input: Callable[[BaseModel, bool], list[str]] | None = None
    # Output rules needing evidence: (validated output, tool observations) -> problems
    check_output: Callable[[BaseModel, list[dict[str, Any]]], list[str]] | None = None

    @property
    def ref(self) -> str:
        return f"{self.agent_id}@{self.version}"


# ── Model step protocol ─────────────────────────────────────────────────────


class AgentStep(BaseModel):
    """
    What the model must return on every step. There is deliberately no free-text
    reasoning field: only the decision is persisted, never chain-of-thought.
    """

    model_config = ConfigDict(extra="forbid")

    action: Literal["tool_call", "final"]
    tool: str | None = Field(default=None, max_length=80)
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None


STEP_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["tool_call", "final"]},
        "tool": {"type": "string"},
        "input": {"type": "object"},
        "output": {"type": "object"},
    },
    "required": ["action"],
}


# ── Results ─────────────────────────────────────────────────────────────────


class ActionRecord(BaseModel):
    seq: int
    step: int
    kind: Literal["tool_call", "final", "invalid_response"]
    tool: str | None = None
    status: str
    input_sha256: str | None = None
    error_code: str | None = None
    duration_ms: int | None = None


class UsageSummary(BaseModel):
    requests: int = 0
    tokens: int = 0
    cost_micros: int = 0
    failed_requests: int = 0


class AgentResult(BaseModel):
    """Structured, user-safe outcome. No raw provider output and no reasoning text."""

    execution_id: str
    agent_id: str
    agent_version: int
    status: Literal["queued", "running", "awaiting_approval", "succeeded", "failed", "cancelled"]
    output: dict[str, Any] | None = None
    completion_reason: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    steps_used: int = 0
    actions: list[ActionRecord] = Field(default_factory=list)
    artifact_ids: list[str] = Field(default_factory=list)
    usage: UsageSummary = Field(default_factory=UsageSummary)
    started_at: Any = None
    completed_at: Any = None
