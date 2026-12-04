"""
Assembly Sandbox agent tools (Phase 6).

Every file operation goes through an isolated workspace copy and every
execution through the sandbox backend, via Boom. Mutating tools require a
person's approval bound to the exact input (workspace revision, command,
image, limits, outputs). Nothing here touches the host filesystem or starts
a process.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from src.agents.contracts import Permission, ToolDefinition, ToolError
from src.agents.engine import ToolContext
from src.platform.artifacts import service as artifacts

Id = Annotated[str, StringConstraints(min_length=1, max_length=36)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _workspace_for(db: Session, ctx: ToolContext, workspace_id: str) -> Any:
    from src.sandbox.models import SandboxWorkspace

    ws = db.get(SandboxWorkspace, workspace_id)
    if ws is None or ws.project_id != ctx.agent.project_id or ws.organization_id != ctx.agent.organization_id:
        raise ToolError("WORKSPACE_NOT_FOUND", "The workspace is not available to this execution.")
    return ws


class WorkspaceListInput(_Strict):
    workspace_id: Id
    path_prefix: Annotated[str, StringConstraints(max_length=300)] | None = None
    limit: int = Field(default=100, ge=1, le=500)


class WorkspaceListOutput(_Strict):
    workspace_id: str
    revision_sha256: str
    files: list[dict[str, Any]]
    total: int


def workspace_list(ctx: ToolContext, value: BaseModel) -> WorkspaceListOutput:
    from src.sandbox import workspace as workspaces

    assert isinstance(value, WorkspaceListInput)
    db = ctx.session_factory()
    try:
        ws = _workspace_for(db, ctx, value.workspace_id)
        rows = [f for f in workspaces.files_of(db, ws) if not value.path_prefix or f.path.startswith(value.path_prefix)]
        return WorkspaceListOutput(
            workspace_id=ws.id,
            revision_sha256=ws.revision_sha256,
            total=len(rows),
            files=[{"path": f.path, "size": f.size_bytes, "origin": f.origin} for f in rows[: value.limit]],
        )
    finally:
        db.close()


class WorkspaceReadInput(_Strict):
    workspace_id: Id
    path: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class WorkspaceReadOutput(_Strict):
    path: str
    content: str
    revision_sha256: str


def workspace_read(ctx: ToolContext, value: BaseModel) -> WorkspaceReadOutput:
    from src.sandbox import workspace as workspaces

    assert isinstance(value, WorkspaceReadInput)
    db = ctx.session_factory()
    try:
        ws = _workspace_for(db, ctx, value.workspace_id)
        try:
            data = workspaces.read_file(db, ws, value.path, max_bytes=32 * 1024)
        except workspaces.WorkspaceError as exc:
            raise ToolError(exc.code, exc.message) from None
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolError("NOT_TEXT", "Only UTF-8 text files can be read.") from None
        return WorkspaceReadOutput(path=value.path, content=text, revision_sha256=ws.revision_sha256)
    finally:
        db.close()


class WorkspaceWriteInput(_Strict):
    workspace_id: Id
    path: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    content: Annotated[str, StringConstraints(max_length=256 * 1024)]


class WorkspaceWriteOutput(_Strict):
    path: str
    sha256: str
    revision_sha256: str


def workspace_write(ctx: ToolContext, value: BaseModel) -> WorkspaceWriteOutput:
    from src.sandbox import workspace as workspaces

    assert isinstance(value, WorkspaceWriteInput)
    db = ctx.session_factory()
    try:
        ws = _workspace_for(db, ctx, value.workspace_id)
        try:
            row = workspaces.write_file(db, ws, value.path, value.content.encode("utf-8"))
        except workspaces.WorkspaceError as exc:
            db.rollback()
            raise ToolError(exc.code, exc.message) from None
        revision = ws.revision_sha256
        db.commit()
        return WorkspaceWriteOutput(path=row.path, sha256=row.sha256, revision_sha256=revision)
    finally:
        db.close()


class SandboxOutput(_Strict):
    path: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    media_type: Annotated[str, StringConstraints(min_length=1, max_length=100)] = "application/octet-stream"
    max_bytes: int = Field(default=1024 * 1024, ge=1, le=10 * 1024 * 1024)


class SandboxExecuteInput(_Strict):
    workspace_id: Id
    workspace_revision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    image: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    command: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=64)
    purpose: Literal["build", "test", "lint", "typecheck", "install", "run", "preview", "custom"]
    outputs: list[SandboxOutput] = Field(default_factory=list, max_length=20)
    limits: dict[str, int] = Field(default_factory=dict, max_length=6)


class SandboxExecuteOutput(_Strict):
    job_id: str
    run_id: str
    spec_sha256: str
    status: str


def sandbox_execute(ctx: ToolContext, value: BaseModel) -> SandboxExecuteOutput:
    from src.agents.sanitize import sha256_json
    from src.sandbox import service as sandbox
    from src.sandbox import workspace as workspaces

    from .definitions import build_registry
    from .sandbox import create_execution

    assert isinstance(value, SandboxExecuteInput)
    db = ctx.session_factory()
    try:
        _workspace_for(db, ctx, value.workspace_id)
        req = sandbox.ExecutionRequest(
            workspace_id=value.workspace_id,
            workspace_revision=value.workspace_revision,
            image=value.image,
            command=tuple(value.command),
            purpose=value.purpose,
            outputs=tuple(o.model_dump() for o in value.outputs),
            limits=tuple(sorted(value.limits.items())),
        )
        key = f"agent:{ctx.agent.execution_id}:{sha256_json(value.model_dump(mode='json'))[:32]}"
        try:
            # The agent approval bound this exact input; replays (at-least-once tools) reuse the same run.
            job, _ = create_execution(
                db,
                build_registry(),
                project_id=ctx.agent.project_id,
                organization_id=ctx.agent.organization_id,
                req=req,
                actor_id=ctx.agent.created_by,
                idempotency_key=key,
                approval_source=f"agent:{ctx.agent.execution_id}",
            )
        except (sandbox.SandboxError, workspaces.WorkspaceError) as exc:
            db.rollback()
            raise ToolError(exc.code, exc.message) from None
        return SandboxExecuteOutput(job_id=job.id, run_id=job.run_id, spec_sha256=job.spec_sha256, status=job.status)
    finally:
        db.close()


class SandboxInspectInput(_Strict):
    job_id: Id


class SandboxInspectOutput(_Strict):
    job_id: str
    status: str
    exit_code: int | None
    failure_code: str | None
    output_artifact_ids: list[str]
    stdout_head: str


def sandbox_inspect(ctx: ToolContext, value: BaseModel) -> SandboxInspectOutput:
    from src.sandbox.models import SandboxJob

    assert isinstance(value, SandboxInspectInput)
    db = ctx.session_factory()
    try:
        job = db.get(SandboxJob, value.job_id)
        if job is None or job.project_id != ctx.agent.project_id:
            raise ToolError("JOB_NOT_FOUND", "The sandbox job is not available to this execution.")
        head = ""
        row = artifacts.get_for_project(db, job.project_id, job.stdout_artifact_id or "")
        if row is not None:
            try:
                head = artifacts.read(db, row).data[:4096].decode("utf-8", errors="replace")
            except artifacts.ArtifactIntegrityError:
                head = ""
        return SandboxInspectOutput(
            job_id=job.id,
            status=job.status,
            exit_code=job.exit_code,
            failure_code=job.failure_code,
            output_artifact_ids=list(job.output_artifact_ids),
            stdout_head=head,
        )
    finally:
        db.close()


SANDBOX_TOOLS = (
    ToolDefinition(
        "workspace.list",
        1,
        "List files in a sandbox workspace (an isolated copy of a snapshot).",
        WorkspaceListInput,
        WorkspaceListOutput,
        frozenset({Permission.WORKSPACE_READ}),
        workspace_list,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "workspace.read",
        1,
        "Read a UTF-8 text file (<= 32 KiB) from a sandbox workspace.",
        WorkspaceReadInput,
        WorkspaceReadOutput,
        frozenset({Permission.WORKSPACE_READ}),
        workspace_read,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "workspace.write",
        1,
        "Create or replace a file in a sandbox workspace (needs approval; changes "
        "the workspace revision; the source snapshot is never modified).",
        WorkspaceWriteInput,
        WorkspaceWriteOutput,
        frozenset({Permission.WORKSPACE_WRITE}),
        workspace_write,
        requires_approval=True,
        mutating=True,
        timeout_seconds=15,
    ),
    ToolDefinition(
        "sandbox.execute",
        1,
        "Run an argument-array command in the isolated sandbox against an exact "
        "workspace revision (needs approval bound to this exact input).",
        SandboxExecuteInput,
        SandboxExecuteOutput,
        frozenset({Permission.SANDBOX_EXECUTE}),
        sandbox_execute,
        requires_approval=True,
        mutating=True,
        timeout_seconds=30,
    ),
    ToolDefinition(
        "sandbox.inspect",
        1,
        "Status, exit code, artifacts and the start of stdout of a sandbox job.",
        SandboxInspectInput,
        SandboxInspectOutput,
        frozenset({Permission.WORKSPACE_READ}),
        sandbox_inspect,
        timeout_seconds=10,
    ),
)
