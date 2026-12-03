"""
Task-scoped agent execution context (Phase 4).

Carries ONLY what one execution needs: trusted ids set by Boom, the
validated input, the bound snapshot reference, the permitted artifact ids,
tools and permissions after task-level narrowing, the deadline and stop
signal. It holds no settings object, no environment, no credentials and no
database session; tools receive their own narrowly scoped services.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any

from .contracts import UNAVAILABLE_PERMISSIONS, AgentDefinition, Permission


@dataclass(frozen=True)
class SnapshotRef:
    version: int
    sha256: str


@dataclass(frozen=True)
class AgentContext:
    execution_id: str
    run_id: str
    task_id: str
    organization_id: str
    project_id: str
    agent_id: str
    agent_version: int
    attempt_number: int
    fencing_token: int
    created_by: str | None
    input: MappingProxyType  # read-only view of the validated input
    snapshot: SnapshotRef | None
    artifact_ids: frozenset[str]
    permitted_tools: frozenset[str]
    permissions: frozenset[Permission]
    deadline_at: datetime | None
    correlation_id: str
    should_stop: Callable[[], bool] = field(repr=False, compare=False, default=lambda: False)

    def input_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(dict(self.input)))


def task_permissions(definition: AgentDefinition, *, snapshot_bound: bool) -> frozenset[Permission]:
    """The agent's declared permissions, narrowed to what this task can legitimately use."""
    granted = set(definition.permissions) - set(UNAVAILABLE_PERMISSIONS)
    if not snapshot_bound:
        granted.discard(Permission.READ_SPECIFICATION)  # nothing approved to read
    return frozenset(granted)


def build_context(
    definition: AgentDefinition,
    *,
    tool_permissions: dict[str, frozenset[Permission]],
    execution_id: str,
    run_id: str,
    task_id: str,
    organization_id: str,
    project_id: str,
    attempt_number: int,
    fencing_token: int,
    created_by: str | None,
    validated_input: dict[str, Any],
    snapshot: SnapshotRef | None,
    artifact_ids: frozenset[str],
    deadline_at: datetime | None,
    should_stop: Callable[[], bool],
) -> AgentContext:
    permissions = task_permissions(definition, snapshot_bound=snapshot is not None)
    permitted = frozenset(ref for ref in definition.tools if tool_permissions.get(ref, frozenset()) <= permissions)
    return AgentContext(
        execution_id=execution_id,
        run_id=run_id,
        task_id=task_id,
        organization_id=organization_id,
        project_id=project_id,
        agent_id=definition.agent_id,
        agent_version=definition.version,
        attempt_number=attempt_number,
        fencing_token=fencing_token,
        created_by=created_by,
        input=MappingProxyType(json.loads(json.dumps(validated_input))),
        snapshot=snapshot,
        artifact_ids=artifact_ids,
        permitted_tools=permitted,
        permissions=permissions,
        deadline_at=deadline_at,
        correlation_id=run_id,
        should_stop=should_stop,
    )
