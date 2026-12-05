"""
Assembly Sandbox on Boom (Phase 6, ADR-015).

Workflow `sandbox_execution@1` (one run per job):

    prepare ─> approval (gate) ─> execute ─> collect ─> cleanup

- prepare: verifies the workspace is usable and unchanged since the request
  (revision hash) and that its content materializes from verified blobs.
- approval: Boom's existing gate. Passes immediately only when policy needs no
  approval or an approval already bound to this exact spec hash exists;
  otherwise it waits (no worker held) until an owner/admin decides.
- execute: re-checks the approval binding and the spec hash (tamper = refuse),
  acquires concurrency slots, reconciles any previous attempt, runs the job in
  the configured isolated backend (deadline + cancellation kill the
  container), stores the bounded result and always cleans up runtime resources.
- collect: parses the result with the hardened archive reader and registers
  logs and declared outputs as hashed artifacts.
- cleanup: verifies that no runtime resource remains.

The API and these handlers never execute project code; only the backend's
isolated container does. Every write is fenced (run lock + fencing token).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.boom.engine import (
    GateDecision,
    TaskCancelled,
    TaskContext,
    TaskFailure,
    TaskOutcome,
    TaskSpec,
    WorkflowDefinition,
)
from src.boom.engine import service as boom
from src.boom.engine.models import Task, WorkflowRun
from src.boom.sandbox_contract import SandboxJobSpec
from src.config import get_settings
from src.platform.artifacts import service as artifacts
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import TERMINAL_JOB_STATES, SandboxJob, SandboxWorkspace, transition
from src.sandbox.runtime import PreparedJob, RuntimeUnavailable

from .project_intel import _fenced

WORKFLOW = "sandbox_execution"
RECONCILE_WORKFLOW = "sandbox_reconcile"


def sandbox_execution_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        WORKFLOW,
        1,
        (
            TaskSpec(
                "prepare", "sandbox.prepare", max_attempts=3, attempt_timeout_seconds=300, total_timeout_seconds=900
            ),
            TaskSpec("approval", "sandbox.approval", depends_on=(("prepare", "succeeded"),)),
            TaskSpec(
                "execute",
                "sandbox.execute",
                depends_on=(("approval", "succeeded"),),
                max_attempts=3,
                attempt_timeout_seconds=3900,
                total_timeout_seconds=4 * 3600,
                retry_base_seconds=15.0,
                retry_cap_seconds=120.0,
            ),
            TaskSpec(
                "collect",
                "sandbox.collect",
                depends_on=(("execute", "succeeded"),),
                max_attempts=3,
                attempt_timeout_seconds=300,
                total_timeout_seconds=900,
            ),
            TaskSpec(
                "cleanup",
                "sandbox.cleanup",
                depends_on=(("collect", "completed"),),
                max_attempts=5,
                attempt_timeout_seconds=120,
                total_timeout_seconds=1800,
            ),
        ),
    )


def reconcile_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        RECONCILE_WORKFLOW,
        1,
        (
            TaskSpec(
                "reconcile", "sandbox.reconcile", max_attempts=3, attempt_timeout_seconds=300, total_timeout_seconds=900
            ),
        ),
    )


def job_for_run(db: Session, run_id: str) -> SandboxJob | None:
    return db.execute(select(SandboxJob).where(SandboxJob.run_id == run_id)).scalar_one_or_none()


def create_execution(
    db: Session,
    registry: Any,
    *,
    project_id: str,
    organization_id: str,
    req: sandbox.ExecutionRequest,
    actor_id: str | None,
    idempotency_key: str | None = None,
    approval_source: str | None = None,
) -> tuple[SandboxJob, bool]:
    """
    Validates the request, creates the Boom run and the immutable job record. When
    `approval_source` is given (an agent approval bound to this exact request), the job
    is pre-approved for its spec hash; any later change fails the binding check.
    """
    sandbox.validate_request(req)
    ws = db.get(SandboxWorkspace, req.workspace_id)
    if ws is None or ws.project_id != project_id:
        raise sandbox.SandboxError("WORKSPACE_NOT_FOUND", "Workspace not found in this project.", 404)
    workspaces.ensure_usable(ws)
    if ws.revision_sha256 != req.workspace_revision:
        raise sandbox.SandboxError(
            "WORKSPACE_REVISION_MISMATCH", "The workspace changed; request execution against its current revision."
        )
    run, created = boom.create_run(
        db,
        registry,
        project_id=project_id,
        organization_id=organization_id,
        workflow_type=WORKFLOW,
        run_input=req.run_input(),
        actor_id=actor_id,
        idempotency_key=idempotency_key,
    )
    existing = job_for_run(db, run.id)
    if existing is not None:
        return existing, False
    execute_task = db.execute(select(Task).where(Task.run_id == run.id, Task.key == "execute")).scalar_one()
    import uuid

    job_id = str(uuid.uuid4())
    settings = get_settings()
    profile = "fake" if settings.sandbox_backend == "fake" else settings.sandbox_isolation
    spec = sandbox.build_spec(
        job_id=job_id, run_id=run.id, task_id=execute_task.id, workspace=ws, req=req, profile=profile
    ).model_dump(mode="json")
    digest = sandbox.spec_hash(spec)
    reasons = sandbox.approval_reasons(db, req, ws)
    job = SandboxJob(
        id=job_id,
        organization_id=organization_id,
        project_id=project_id,
        workspace_id=ws.id,
        run_id=run.id,
        spec=spec,
        spec_sha256=digest,
        workspace_revision_sha256=req.workspace_revision,
        image_ref=spec["image"]["reference"],
        purpose=req.purpose,
        status="queued",
        requires_approval=bool(reasons),
        approval_reasons=reasons,
        runtime_profile=profile,
        cleanup_status="pending",
        created_by=actor_id,
        resources={},
        output_artifact_ids=[],
        collection={},
    )
    if approval_source and reasons:
        job.approved_spec_sha256, job.approved_at, job.approval_source = digest, datetime.now(UTC), approval_source
    db.add(job)
    boom.lock_run(db, run.id, datetime.now(UTC))
    boom.emit(
        db,
        run.id,
        "SANDBOX_EXECUTION_REQUESTED",
        actor=f"user:{actor_id}" if actor_id else "system",
        payload={
            "job_id": job_id,
            "image": job.image_ref,
            "command": list(req.command),
            "purpose": req.purpose,
            "spec_sha256": digest,
            "requires_approval": bool(reasons),
            "reasons": reasons,
        },
    )
    db.commit()
    return job, created


def cancel_job(db: Session, registry: Any, job_id: str, *, actor: str) -> None:
    """
    Cancels a sandbox job's Boom run and records the cancellation without ever
    overwriting a result the worker has just recorded (compare-and-set). Shared
    by the sandbox API and by callers that own sandbox jobs (Quality Guardian).
    """
    job = db.get(SandboxJob, job_id)
    if job is None or job.status in TERMINAL_JOB_STATES:
        return
    try:
        boom.cancel_run(db, registry, job.run_id, actor=actor)
    except boom.InvalidRunState:
        db.rollback()
    db.expire_all()
    db.execute(
        update(SandboxJob)
        .where(SandboxJob.id == job_id, SandboxJob.status.in_(("queued", "preparing", "awaiting_approval")))
        .values(status="cancelled", failure_code="CANCELLED", completed_at=datetime.now(UTC))
    )  # never reached the runtime
    db.execute(
        update(SandboxJob).where(SandboxJob.id == job_id, SandboxJob.status == "running").values(status="cancelling")
    )  # the execute task kills the container on its next check, then records `cancelled`
    db.commit()


class _Handler:
    version = 1
    mode: Literal["worker", "gate"] = "worker"
    task_type = ""

    def __init__(self, session_factory: Callable[[], Session], backend_factory: Callable[[], Any]):
        self.session_factory = session_factory
        self.backend_factory = backend_factory

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:  # pragma: no cover
        raise NotImplementedError

    def _job(self, ctx: TaskContext) -> SandboxJob:
        job = job_for_run(ctx.db, ctx.run_id)
        if job is None or job.project_id != ctx.project_id:
            raise TaskFailure("JOB_NOT_FOUND", "The sandbox job record is missing.", retryable=False)
        return job

    def _update(
        self, ctx: TaskContext, job_id: str, event: tuple[str, dict[str, Any]] | None = None, **changes: Any
    ) -> None:
        def write(session: Session) -> None:
            job = session.get(SandboxJob, job_id, populate_existing=True)
            assert job is not None
            if "status" in changes:
                if job.status in ("cancelled", "cancelling") and changes["status"] not in ("cancelled", "failed"):
                    raise TaskCancelled()
                transition(job, changes.pop("status"))
            for k, v in changes.items():
                setattr(job, k, v)
            job.updated_at = datetime.now(UTC)
            if event:
                boom.emit(
                    session,
                    ctx.run_id,
                    event[0],
                    actor="sandbox",
                    task_id=ctx.task_id,
                    payload={"job_id": job_id, **event[1]},
                )

        _fenced(ctx, self.session_factory, write)


class PrepareHandler(_Handler):
    task_type = "sandbox.prepare"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        job = self._job(ctx)
        ws = ctx.db.get(SandboxWorkspace, job.workspace_id)
        if ws is None:
            raise TaskFailure("WORKSPACE_NOT_FOUND", "The workspace no longer exists.", retryable=False)
        try:
            workspaces.ensure_usable(ws)
            if ws.revision_sha256 != job.workspace_revision_sha256:
                raise workspaces.WorkspaceError("WORKSPACE_CHANGED", "The workspace changed after the request.")
            materialized = workspaces.materialize(ctx.db, ws)
        except workspaces.WorkspaceError as exc:
            ctx.db.rollback()
            self._update(
                ctx,
                job.id,
                ("SANDBOX_JOB_FAILED", {"code": exc.code}),
                status="failed",
                failure_code=exc.code,
                failure_message=exc.message,
            )
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        ctx.db.rollback()
        inputs = {"files": len(materialized.manifest), "revision_sha256": materialized.revision_sha256}
        self._update(
            ctx,
            job.id,
            ("SANDBOX_INPUT_MATERIALIZED", inputs),
            status="preparing" if job.status == "queued" else job.status,
            collection={"inputs": inputs},
        )
        if job.requires_approval and job.approved_spec_sha256 != job.spec_sha256:
            self._update(
                ctx,
                job.id,
                ("SANDBOX_APPROVAL_REQUESTED", {"spec_sha256": job.spec_sha256, "reasons": job.approval_reasons}),
                status="awaiting_approval",
            )
        return TaskOutcome.succeeded(job_id=job.id, files=len(materialized.manifest))


class ApprovalGate(_Handler):
    task_type = "sandbox.approval"
    mode: Literal["worker", "gate"] = "gate"

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:
        job = job_for_run(db, run.id)
        if job is None:
            return GateDecision("wait", "No job record.")
        if not job.requires_approval:
            return GateDecision("pass", "Policy: no approval required for this operation.")
        if job.approved_spec_sha256 == job.spec_sha256:
            return GateDecision("pass", f"Approved ({job.approval_source}).")
        return GateDecision("wait", "Waiting for an owner/admin to approve this exact operation.")


class ExecuteHandler(_Handler):
    task_type = "sandbox.execute"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        job = self._job(ctx)
        spec = SandboxJobSpec.model_validate(job.spec)
        if sandbox.spec_hash(job.spec) != job.spec_sha256:
            self._fail(ctx, job.id, "SPEC_TAMPERED", "The stored job spec no longer matches its hash.")
        if job.requires_approval and job.approved_spec_sha256 != job.spec_sha256:
            self._fail(ctx, job.id, "APPROVAL_MISMATCH", "No approval is bound to this exact operation.")
        ws = ctx.db.get(SandboxWorkspace, job.workspace_id)
        assert ws is not None
        try:
            if ws.revision_sha256 != job.workspace_revision_sha256:
                raise workspaces.WorkspaceError("WORKSPACE_CHANGED", "The workspace changed after approval.")
            materialized = workspaces.materialize(ctx.db, ws)
        except workspaces.WorkspaceError as exc:
            ctx.db.rollback()
            self._fail(ctx, job.id, exc.code, exc.message)
        ctx.db.rollback()
        try:
            backend = self.backend_factory()
            backend.verify()  # fail closed before anything runs
        except RuntimeUnavailable as exc:
            self._fail(ctx, job.id, exc.code, exc.message)

        def take_slots(session: Session) -> str:
            row = session.get(SandboxJob, job.id, populate_existing=True)
            assert row is not None
            if row.status in ("cancelled", "cancelling"):
                transition(row, "cancelled")
                row.failure_code, row.completed_at = "CANCELLED", row.completed_at or datetime.now(UTC)
                return "cancelled"
            if not sandbox.acquire_slots(session, row):
                return "busy"
            if row.status != "running":
                transition(row, "running")
            row.attempts += 1
            row.backend, row.backend_version = backend.name, backend.version()
            row.started_at = row.started_at or datetime.now(UTC)
            boom.emit(
                session,
                ctx.run_id,
                "SANDBOX_JOB_STARTED",
                actor="sandbox",
                task_id=ctx.task_id,
                payload={
                    "job_id": job.id,
                    "backend": row.backend_version,
                    "image": row.image_ref,
                    "attempt": row.attempts,
                    "limits": spec.limits.model_dump(),
                },
            )
            return "started"

        slot_state = _fenced(ctx, self.session_factory, take_slots)
        if slot_state == "cancelled":
            raise TaskCancelled()
        if slot_state == "busy":
            raise TaskFailure(
                "CONCURRENCY_LIMIT", "The sandbox concurrency limit is reached; retrying.", retryable=True
            )
        s = get_settings()
        prepared = PreparedJob(
            job_id=job.id,
            organization_id=job.organization_id,
            project_id=job.project_id,
            image_ref=spec.image.reference,
            command=tuple(spec.command),
            working_dir=spec.working_dir or "",
            environment=dict(spec.environment),
            wall_clock_seconds=spec.limits.wall_clock_seconds,
            cpu_millicores=spec.limits.cpu_millicores,
            memory_mib=spec.limits.memory_mib,
            max_processes=spec.limits.max_processes,
            disk_mib=spec.limits.disk_mib,
            tmp_mib=s.sandbox_tmp_mib,
            max_output_bytes=spec.limits.max_output_bytes,
            max_log_bytes=s.sandbox_max_log_bytes,
            input_tar=materialized.tar,
        )
        cleaned = False
        try:
            result = backend.run(prepared, lambda: ctx.should_stop() or self._cancel_requested(ctx))
        finally:
            try:
                cleaned = backend.cleanup(job.id)
            except Exception:  # noqa: BLE001 — reported as cleanup failure, reconciled later
                cleaned = False

        def finish(session: Session) -> str | None:
            row = session.get(SandboxJob, job.id, populate_existing=True)
            assert row is not None
            sandbox.release_slots(session, job.id)
            row.completed_at = result.completed_at or datetime.now(UTC)
            if row.started_at and result.completed_at:
                started = row.started_at.replace(tzinfo=UTC) if row.started_at.tzinfo is None else row.started_at
                row.duration_ms = int((result.completed_at - started).total_seconds() * 1000)
            row.resources = {**result.resources, "reconciled_previous_attempt": result.reconciled_previous_attempt}
            row.cleanup_status = "done" if cleaned else "failed"
            artifact_id = None
            if row.status == "cancelling":  # a person cancelled while the container ran: that decision wins
                transition(row, "cancelled")
                row.exit_code, row.failure_code = result.exit_code, "CANCELLED"
                row.failure_message = "Cancelled while running."
            elif result.status == "completed" and result.result_tar is not None:
                artifact_id = artifacts.register(
                    session,
                    organization_id=row.organization_id,
                    project_id=row.project_id,
                    artifact_type="sandbox_result",
                    name=f"sandbox-{row.id}-result.tar",
                    data=result.result_tar,
                    media_type="application/x-tar",
                    run_id=row.run_id,
                    task_id=ctx.task_id,
                    attempt_number=ctx.attempt_number,
                    metadata={"job_id": row.id, "spec_sha256": row.spec_sha256},
                    created_by=row.created_by,
                ).id
                row.result_artifact_id = artifact_id
                transition(row, "collecting")
            else:
                transition(row, {"cancelled": "cancelled", "expired": "expired"}.get(result.status, "failed"))
                row.exit_code, row.failure_code = result.exit_code, result.failure_code
                row.failure_message = result.failure_message
            boom.emit(
                session,
                ctx.run_id,
                "SANDBOX_JOB_FINISHED",
                actor="sandbox",
                task_id=ctx.task_id,
                payload={
                    "job_id": row.id,
                    "status": result.status,
                    "code": result.failure_code,
                    "duration_ms": row.duration_ms,
                    "cleanup": row.cleanup_status,
                    "oom_killed": result.resources.get("oom_killed", False),
                },
            )
            return artifact_id

        result_artifact_id = _fenced(ctx, self.session_factory, finish)
        if result.status == "cancelled" or self._job_status(job.id) == "cancelled":
            raise TaskCancelled()
        if result.status != "completed":
            retryable = result.failure_code in ("RUNTIME_ERROR",)
            raise TaskFailure(
                result.failure_code or "SANDBOX_FAILED", result.failure_message or "", retryable=retryable
            )
        return TaskOutcome.succeeded(job_id=job.id, result_artifact_id=result_artifact_id, cleaned=cleaned)

    def _job_status(self, job_id: str) -> str | None:
        db = self.session_factory()
        try:
            row = db.get(SandboxJob, job_id)
            return row.status if row else None
        finally:
            db.close()

    def _cancel_requested(self, ctx: TaskContext) -> bool:
        db = self.session_factory()
        try:
            run = db.get(WorkflowRun, ctx.run_id)
            return run is not None and run.cancel_requested_at is not None
        finally:
            db.close()

    def _fail(self, ctx: TaskContext, job_id: str, code: str, message: str) -> None:
        self._update(
            ctx,
            job_id,
            ("SANDBOX_JOB_FAILED", {"code": code}),
            status="failed",
            failure_code=code,
            failure_message=message,
            completed_at=datetime.now(UTC),
        )
        raise TaskFailure(code, message, retryable=False)


class CollectHandler(_Handler):
    task_type = "sandbox.collect"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        job = self._job(ctx)
        if job.status != "collecting":
            ctx.db.rollback()
            return TaskOutcome.succeeded(job_id=job.id, collected=job.output_artifact_ids, cached=True)
        row = artifacts.get_for_project(ctx.db, job.project_id, job.result_artifact_id or "")
        if row is None:
            raise TaskFailure("RESULT_MISSING", "The stored sandbox result is missing.", retryable=False)
        try:
            data = artifacts.read(ctx.db, row).data
        except artifacts.ArtifactIntegrityError:
            raise TaskFailure(
                "RESULT_INTEGRITY_FAILED", "The stored result failed verification.", retryable=False
            ) from None
        spec = SandboxJobSpec.model_validate(job.spec)
        ctx.db.rollback()
        try:
            collected = sandbox.parse_result(data, spec)
        except sandbox.SandboxError as exc:
            self._update(
                ctx,
                job.id,
                ("SANDBOX_JOB_FAILED", {"code": exc.code}),
                status="failed",
                failure_code=exc.code,
                failure_message=exc.message,
            )
            raise TaskFailure(exc.code, exc.message, retryable=False) from None

        def write(session: Session) -> dict[str, Any]:
            row = session.get(SandboxJob, job.id, populate_existing=True)
            assert row is not None
            ids = sandbox.register_outputs(session, row, collected, task_id=ctx.task_id, attempt=ctx.attempt_number)
            row.stdout_artifact_id, row.stderr_artifact_id, row.output_artifact_ids = (
                ids["stdout"],
                ids["stderr"],
                ids["outputs"],
            )
            row.exit_code = collected.exit_code
            row.collection = {
                **(row.collection or {}),
                "dropped_outputs": collected.dropped,
                "stdout_bytes": collected.stdout_bytes,
                "stderr_bytes": collected.stderr_bytes,
            }
            if collected.exit_code == 0:
                transition(row, "completed")
            else:
                transition(row, "failed")
                row.failure_code, row.failure_message = "COMMAND_FAILED", f"exit status {collected.exit_code}"
            boom.emit(
                session,
                ctx.run_id,
                "SANDBOX_ARTIFACTS_COLLECTED",
                actor="sandbox",
                task_id=ctx.task_id,
                payload={
                    "job_id": row.id,
                    "outputs": len(ids["outputs"]),
                    "dropped": len(collected.dropped),
                    "exit_code": collected.exit_code,
                },
            )
            return ids

        ids = _fenced(ctx, self.session_factory, write)
        return TaskOutcome.succeeded(job_id=job.id, exit_code=collected.exit_code, outputs=ids["outputs"])


class CleanupHandler(_Handler):
    task_type = "sandbox.cleanup"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        job = self._job(ctx)
        ctx.db.rollback()
        try:
            backend = self.backend_factory()
            clean = backend.cleanup(job.id)
        except RuntimeUnavailable:
            clean = False
        if not clean:
            self._update(ctx, job.id, ("SANDBOX_CLEANUP_FAILED", {}), cleanup_status="failed")
            raise TaskFailure("CLEANUP_FAILED", "Runtime resources could not be removed; retrying.", retryable=True)
        self._update(ctx, job.id, ("SANDBOX_WORKSPACE_CLEANED", {}), cleanup_status="done")
        return TaskOutcome.succeeded(job_id=job.id, cleaned=True)


class ReconcileHandler(_Handler):
    task_type = "sandbox.reconcile"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        ctx.db.rollback()
        try:
            backend = self.backend_factory()
        except RuntimeUnavailable as exc:
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        scope = ctx.run_input.get("project_id")

        def write(session: Session) -> dict[str, Any]:
            report = sandbox.reconcile(session, backend, project_id=scope)
            boom.emit(
                session,
                ctx.run_id,
                "SANDBOX_RECONCILED",
                actor="sandbox",
                task_id=ctx.task_id,
                payload={k: (len(v) if isinstance(v, list) else v) for k, v in report.items()},
            )
            return report

        return TaskOutcome.succeeded(**_fenced(ctx, self.session_factory, write))


def register(
    registry: Any, session_factory: Callable[[], Session], backend_factory: Callable[[], Any] | None = None
) -> None:
    factory = backend_factory or sandbox.get_backend
    for handler in (PrepareHandler, ApprovalGate, ExecuteHandler, CollectHandler, CleanupHandler, ReconcileHandler):
        registry.register_handler(handler(session_factory, factory))
    registry.register_workflow(sandbox_execution_workflow())
    registry.register_workflow(reconcile_workflow())
    registry.set_workflow_owner(WORKFLOW, "sandbox")
    registry.set_workflow_owner(RECONCILE_WORKFLOW, "sandbox")
