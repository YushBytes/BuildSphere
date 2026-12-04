"""
Assembly Sandbox API (Phase 6). Base: /v1/projects/{project_id}/sandbox

Every route needs the service API key and a platform user (ADR-012: the
`dev_header` identity is an unverified development stub). Project membership
is checked on every route; ids from other projects return 404. Handlers
validate, record and read; they never execute anything: execution happens in
Boom (`sandbox_execution@1`) inside the isolated backend.
"""

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import TaskSummary, get_registry
from src.boom.engine.models import Task
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.models import Project, User
from src.platform.services import audit
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import TERMINAL_JOB_STATES, SandboxJob, SandboxWorkspace, transition
from src.sandbox.runtime import RuntimeUnavailable

from .sandbox import RECONCILE_WORKFLOW, create_execution

router = APIRouter(
    prefix="/v1/projects/{project_id}/sandbox", dependencies=[Depends(require_api_key)], tags=["assembly-sandbox"]
)


def _error(status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "detail": detail, **extra})


def _workspace(db: Session, project: Project, workspace_id: str) -> SandboxWorkspace:
    ws = db.get(SandboxWorkspace, workspace_id)
    if ws is None or ws.project_id != project.id:
        raise NotFoundError(f"Workspace {workspace_id} not found.")
    return ws


def _ws_view(ws: SandboxWorkspace) -> dict[str, Any]:
    return {
        "id": ws.id,
        "snapshot_id": ws.snapshot_id,
        "source_manifest_sha256": ws.source_manifest_sha256,
        "revision": ws.revision,
        "revision_sha256": ws.revision_sha256,
        "status": ws.status,
        "file_count": ws.file_count,
        "total_bytes": ws.total_bytes,
        "expires_at": ws.expires_at.isoformat(),
        "cleaned_at": ws.cleaned_at.isoformat() if ws.cleaned_at else None,
        "created_at": ws.created_at.isoformat(),
    }


# ── Workspaces ──────────────────────────────────────────────────────────────


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: str = Field(min_length=1, max_length=36)


@router.post("/workspaces", status_code=201)
def create_workspace(
    payload: WorkspaceCreate,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ws = workspaces.create_from_snapshot(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            snapshot_id=payload.snapshot_id,
            actor_id=user.id,
        )
    except workspaces.WorkspaceError as exc:
        return _error(exc.status, exc.code.lower(), exc.message)
    audit.record(
        db,
        action="sandbox.workspace.created",
        resource_type="sandbox_workspace",
        resource_id=ws.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"snapshot_id": ws.snapshot_id, "revision_sha256": ws.revision_sha256},
    )
    db.commit()
    return _ws_view(ws)


@router.get("/workspaces")
def list_workspaces(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(SandboxWorkspace).where(SandboxWorkspace.project_id == project.id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(SandboxWorkspace.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_ws_view(w) for w in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _ws_view(_workspace(db, project, workspace_id))


@router.get("/workspaces/{workspace_id}/files")
def list_workspace_files(
    workspace_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    path_prefix: str | None = Query(None, max_length=500),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    ws = _workspace(db, project, workspace_id)
    rows = [f for f in workspaces.files_of(db, ws) if not path_prefix or f.path.startswith(path_prefix)]
    return {
        "revision_sha256": ws.revision_sha256,
        "total": len(rows),
        "items": [
            {"path": f.path, "sha256": f.sha256, "size_bytes": f.size_bytes, "origin": f.origin, "revision": f.revision}
            for f in rows[offset : offset + limit]
        ],
    }


@router.post("/workspaces/{workspace_id}/cleanup")
def cleanup_workspace(
    workspace_id: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = _workspace(db, project, workspace_id)
    active = db.execute(
        select(func.count()).where(SandboxJob.workspace_id == ws.id, SandboxJob.status.not_in(TERMINAL_JOB_STATES))
    ).scalar_one()
    if active:
        return _error(409, "workspace_in_use", "The workspace has executions that are not finished.")
    if ws.status != "cleaned":
        from src.sandbox.models import SandboxWorkspaceFile

        db.query(SandboxWorkspaceFile).filter(SandboxWorkspaceFile.workspace_id == ws.id).delete()
        ws.status, ws.cleaned_at, ws.file_count, ws.total_bytes = "cleaned", datetime.now(UTC), 0, 0
        audit.record(
            db,
            action="sandbox.workspace.cleaned",
            resource_type="sandbox_workspace",
            resource_id=ws.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user.id,
            metadata={},
        )
        db.commit()
    return _ws_view(ws)


# ── Executions ──────────────────────────────────────────────────────────────


class OutputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    media_type: str = Field(default="application/octet-stream", min_length=1, max_length=100)
    max_bytes: int = Field(default=10 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)


class ExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str = Field(min_length=1, max_length=36)
    workspace_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    image: str = Field(min_length=1, max_length=64)
    command: list[str] = Field(min_length=1, max_length=64)
    purpose: Literal["build", "test", "lint", "typecheck", "install", "run", "preview", "custom"]
    outputs: list[OutputRequest] = Field(default_factory=list, max_length=100)
    working_dir: str | None = Field(default=None, max_length=200)
    environment: dict[str, str] = Field(default_factory=dict, max_length=16)
    limits: dict[str, int] = Field(default_factory=dict, max_length=6)
    network: Literal["none", "allowlist"] = "none"

    def to_request(self) -> sandbox.ExecutionRequest:
        return sandbox.ExecutionRequest(
            workspace_id=self.workspace_id,
            workspace_revision=self.workspace_revision,
            image=self.image,
            command=tuple(self.command),
            purpose=self.purpose,
            outputs=tuple(o.model_dump() for o in self.outputs),
            working_dir=self.working_dir,
            environment=tuple(sorted(self.environment.items())),
            limits=tuple(sorted(self.limits.items())),
            network=self.network,
        )


def _job(db: Session, project: Project, job_id: str) -> SandboxJob:
    job = db.get(SandboxJob, job_id)
    if job is None or job.project_id != project.id:
        raise NotFoundError(f"Execution {job_id} not found.")
    return job


def _job_view(db: Session, job: SandboxJob) -> dict[str, Any]:
    tasks = list(db.query(Task).filter(Task.run_id == job.run_id).order_by(Task.created_at, Task.key))
    return {
        "id": job.id,
        "run_id": job.run_id,
        "workspace_id": job.workspace_id,
        "status": job.status,
        "purpose": job.purpose,
        "image": job.image_ref,
        "command": job.spec.get("command"),
        "spec_sha256": job.spec_sha256,
        "workspace_revision_sha256": job.workspace_revision_sha256,
        "runtime_profile": job.runtime_profile,
        "backend": job.backend_version,
        "requires_approval": job.requires_approval,
        "approval_reasons": job.approval_reasons,
        "approved": job.approved_spec_sha256 == job.spec_sha256 if job.requires_approval else None,
        "approval_source": job.approval_source,
        "approved_by": job.approved_by,
        "exit_code": job.exit_code,
        "failure_code": job.failure_code,
        "failure_message": job.failure_message,
        "attempts": job.attempts,
        "duration_ms": job.duration_ms,
        "resources": job.resources,
        "limits": job.spec.get("limits"),
        "network": job.spec.get("network"),
        "stdout_artifact_id": job.stdout_artifact_id,
        "stderr_artifact_id": job.stderr_artifact_id,
        "output_artifact_ids": job.output_artifact_ids,
        "collection": job.collection,
        "cleanup_status": job.cleanup_status,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "tasks": [TaskSummary.model_validate(t).model_dump(mode="json") for t in tasks],
    }


@router.post("/executions", status_code=202)
def submit_execution(
    payload: ExecutionCreate,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=255),
):
    try:
        sandbox.get_backend()  # refuse early when no isolated runtime is configured (fail closed)
    except RuntimeUnavailable as exc:
        return _error(503, "sandbox_unavailable", exc.message)
    try:
        job, created = create_execution(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            req=payload.to_request(),
            actor_id=user.id,
            idempotency_key=idempotency_key,
        )
    except sandbox.SandboxError as exc:
        return _error(exc.status, exc.code.lower(), exc.message)
    except workspaces.WorkspaceError as exc:
        return _error(exc.status, exc.code.lower(), exc.message)
    except engine.RunConflict as exc:
        return _error(409, "idempotency_conflict", str(exc))
    except ValueError as exc:  # contract validation (e.g. unsafe output paths)
        return _error(422, "invalid_execution_request", str(exc)[:500])
    response.status_code = 202 if created else 200
    return _job_view(db, job)


@router.get("/executions")
def list_executions(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    workspace_id: str | None = Query(None, max_length=36),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(SandboxJob).where(SandboxJob.project_id == project.id)
    if workspace_id:
        base = base.where(SandboxJob.workspace_id == workspace_id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(SandboxJob.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_job_view(db, j) for j in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/executions/{job_id}")
def get_execution(job_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _job_view(db, _job(db, project, job_id))


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    spec_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(default=None, max_length=2000)


@router.post("/executions/{job_id}/approval")
def decide_execution(
    job_id: str,
    payload: ApprovalDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    job = _job(db, project, job_id)
    gate = db.execute(select(Task).where(Task.run_id == job.run_id, Task.key == "approval")).scalar_one()
    if gate.status != "waiting_approval":
        return _error(409, "not_waiting_for_approval", "This execution is not waiting for approval.")
    if payload.spec_sha256 != job.spec_sha256 or sandbox.spec_hash(job.spec) != job.spec_sha256:
        return _error(409, "spec_mismatch", "The hash does not match the exact operation awaiting approval.")
    now = datetime.now(UTC)
    if payload.decision == "approved":
        job.approved_spec_sha256, job.approved_by, job.approved_at = job.spec_sha256, user.id, now
        job.approval_source = f"user:{user.id}"
    else:
        transition(job, "cancelled")
        job.failure_code, job.failure_message, job.completed_at = "REJECTED", payload.note or "Rejected.", now
    engine.lock_run(db, job.run_id, now)
    engine.emit(
        db,
        job.run_id,
        "SANDBOX_APPROVAL_DECIDED",
        actor=f"user:{user.id}",
        payload={"job_id": job.id, "decision": payload.decision, "spec_sha256": job.spec_sha256},
    )
    audit.record(
        db,
        action=f"sandbox.execution.{payload.decision}",
        resource_type="sandbox_job",
        resource_id=job.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"spec_sha256": job.spec_sha256, "command": job.spec.get("command"), "image": job.image_ref},
    )
    db.commit()
    engine.resolve_gate(
        db, registry, job.run_id, "approval", approved=payload.decision == "approved", actor=f"user:{user.id}"
    )
    db.expire_all()
    return _job_view(db, _job(db, project, job_id))


@router.post("/executions/{job_id}/cancel")
def cancel_execution(
    job_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    job = _job(db, project, job_id)
    if job.status in TERMINAL_JOB_STATES:
        return _error(409, "already_finished", f"The execution is already {job.status}.")
    try:
        engine.cancel_run(db, registry, job.run_id, actor=f"user:{user.id}")
    except engine.InvalidRunState:
        db.rollback()
    db.expire_all()
    # Compare-and-set: the worker may change the status concurrently, and its result must never be overwritten.
    db.execute(
        update(SandboxJob)
        .where(SandboxJob.id == job_id, SandboxJob.status.in_(("queued", "preparing", "awaiting_approval")))
        .values(status="cancelled", failure_code="CANCELLED", completed_at=datetime.now(UTC))
    )  # never reached the runtime
    db.execute(
        update(SandboxJob).where(SandboxJob.id == job_id, SandboxJob.status == "running").values(status="cancelling")
    )  # the execute task kills the container on its next check, then records `cancelled`
    db.commit()
    db.expire_all()
    return _job_view(db, _job(db, project, job_id))


@router.get("/executions/{job_id}/logs", response_class=PlainTextResponse)
def get_logs(
    job_id: str,
    stream: Literal["stdout", "stderr"] = "stdout",
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    job = _job(db, project, job_id)
    artifact_id = job.stdout_artifact_id if stream == "stdout" else job.stderr_artifact_id
    row = artifacts.get_for_project(db, project.id, artifact_id) if artifact_id else None
    if row is None:
        raise NotFoundError("Logs are not available (yet).")
    try:
        data = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored log failed integrity verification.")
    return PlainTextResponse(
        data.decode("utf-8", errors="replace"),
        media_type="text/plain; charset=utf-8",
        headers={
            "X-Content-Type-Options": "nosniff",
            "X-Log-Truncated": str(bool((row.metadata_json or {}).get("truncated"))).lower(),
        },
    )


@router.get("/executions/{job_id}/artifacts")
def list_job_artifacts(job_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    job = _job(db, project, job_id)
    ids = [i for i in [job.stdout_artifact_id, job.stderr_artifact_id, *job.output_artifact_ids] if i]
    items = []
    for artifact_id in ids:
        row = artifacts.get_for_project(db, project.id, artifact_id)
        if row is not None:
            items.append(
                {
                    "id": row.id,
                    "artifact_type": row.artifact_type,
                    "name": row.name,
                    "sha256": row.sha256,
                    "size_bytes": row.size_bytes,
                    "media_type": row.media_type,
                    "metadata": row.metadata_json,
                }
            )
    return {"items": items}


@router.post("/reconcile", status_code=202)
def reconcile(
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    run, _ = engine.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=RECONCILE_WORKFLOW,
        run_input={"project_id": project.id},
        actor_id=user.id,
    )
    return {"run_id": run.id, "status": run.status}
