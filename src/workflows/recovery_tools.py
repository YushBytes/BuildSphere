"""
Recovery Engine agent tools (Phase 8): READ-ONLY views of one recovery case
for the Root-Cause Analyst and Repair Planner. There is no tool that applies,
approves, suppresses or marks anything: agents propose; deterministic policy
validates; people approve; the Assembly Sandbox applies; Quality Guardian
verifies. Files are readable only inside the case's change scope, bounded,
with secret-like values redacted.
"""

import json
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints

from src.agents.contracts import Permission, ToolDefinition, ToolError
from src.agents.engine import ToolContext

MAX_READ = 32 * 1024


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _case(db: Any, ctx: ToolContext) -> Any:
    from src.recovery.models import RecoveryCase

    case = db.get(RecoveryCase, str(ctx.agent.input.get("case_id", "")))
    if case is None or case.project_id != ctx.agent.project_id or case.organization_id != ctx.agent.organization_id:
        raise ToolError("CASE_NOT_FOUND", "The recovery case is not available to this execution.")
    return case


def _context(db: Any, case: Any) -> dict[str, Any]:
    from src.platform.artifacts import service as artifacts

    row = artifacts.get_for_project(db, case.project_id, case.context_artifact_id or "")
    if row is None:
        raise ToolError("CONTEXT_MISSING", "The case context is not available yet.")
    try:
        doc: dict[str, Any] = json.loads(artifacts.read(db, row).data)
    except artifacts.ArtifactIntegrityError:
        raise ToolError("CONTEXT_INTEGRITY_FAILED", "The case context failed verification.") from None
    return doc


class NoInput(_Strict):
    pass


class CaseOutput(_Strict):
    case_id: str
    category: str
    classification: dict[str, Any]
    observations: list[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    targets: list[dict[str, Any]]
    excerpts: list[dict[str, Any]]
    scope: list[str]
    limits: dict[str, Any]


def recovery_case(ctx: ToolContext, value: BaseModel) -> CaseOutput:
    db = ctx.session_factory()
    try:
        case = _case(db, ctx)
        doc = _context(db, case)
        d = case.diagnosis or {}
        return CaseOutput(
            case_id=case.id,
            category=case.category,
            classification=case.classification or {},
            observations=d.get("observations", [])[:40],
            hypotheses=d.get("hypotheses", [])[:5],
            targets=doc["targets"][:20],
            excerpts=doc["excerpts"][:12],
            scope=doc["scope"],
            limits={k: case.policy.get(k) for k in ("max_files_changed", "max_changed_lines", "max_patch_bytes")},
        )
    finally:
        db.close()


class ReadInput(_Strict):
    path: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class ReadOutput(_Strict):
    path: str
    sha256: str
    lines: int
    numbered_content: str
    truncated: bool


def recovery_read_file(ctx: ToolContext, value: BaseModel) -> ReadOutput:
    from src.project_intel.service import BlobStore, ImportFailure
    from src.quality import secrets as qsecrets
    from src.sandbox import workspace as workspaces
    from src.sandbox.models import SandboxWorkspace, SandboxWorkspaceFile

    assert isinstance(value, ReadInput)
    db = ctx.session_factory()
    try:
        case = _case(db, ctx)
        if value.path not in _context(db, case)["scope"]:
            raise ToolError("OUT_OF_SCOPE", "Only files in the case's change scope can be read.")
        ws = db.get(SandboxWorkspace, case.base_workspace_id)
        row = db.get(SandboxWorkspaceFile, (case.base_workspace_id, value.path)) if ws else None
        if ws is None or row is None or ws.revision_sha256 != case.base_revision_sha256:
            raise ToolError("FILE_NOT_FOUND", "No such file in the case baseline.")
        try:
            data = BlobStore(case.organization_id, case.project_id).get(row.sha256, workspaces.MAX_WRITE_BYTES * 4)
        except ImportFailure as exc:
            raise ToolError(exc.code, exc.message) from None
        text = data.decode("utf-8", errors="replace")
        lines = text.split("\n")
        body = "\n".join(f"{n:>5} | {line}" for n, line in enumerate(lines, 1))
        return ReadOutput(
            path=value.path,
            sha256=row.sha256,
            lines=len(lines),
            numbered_content=qsecrets.redact(body)[:MAX_READ],
            truncated=len(body) > MAX_READ,
        )
    finally:
        db.close()


RECOVERY_TOOLS = (
    ToolDefinition(
        "recovery.get_case",
        1,
        "The recovery case named in the input: classification, verified observations, target findings, source "
        "excerpts, change scope and limits. Read-only.",
        NoInput,
        CaseOutput,
        frozenset({Permission.RECOVERY_READ}),
        recovery_case,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "recovery.read_file",
        1,
        "Read a file of the case baseline (only files in the change scope; <= 32 KiB; numbered lines; secrets "
        "redacted). Read-only.",
        ReadInput,
        ReadOutput,
        frozenset({Permission.RECOVERY_READ}),
        recovery_read_file,
        timeout_seconds=10,
    ),
)
