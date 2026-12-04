"""
Assembly Sandbox control plane (Phase 6, ADR-015).

Never executes project code: it validates requests, builds the immutable job
spec (schema 1.1) and its hash, decides whether a person must approve, holds
concurrency slots, asks the configured backend to run the job, collects
outputs safely into the artifact registry and reconciles orphans.
"""

import io
import json
import tarfile
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.boom.sandbox_contract import OutputSpec, ResourceLimits, SandboxJobSpec
from src.config import get_settings
from src.intelligence.contracts import sha256_hex
from src.platform.artifacts import service as artifacts
from src.project_intel.archive import ArchiveError, ArchiveLimits, read_archive

from .models import TERMINAL_JOB_STATES, SandboxJob, SandboxSlot, SandboxWorkspace
from .runtime import RuntimeUnavailable, SandboxBackend

# Exact argument arrays that may run without a person's approval (after the workspace's first approved run).
TEMPLATES: dict[str, list[list[str]]] = {
    "python-3.12": [
        ["python", "-m", "pytest", "-q"],
        ["pytest", "-q"],
        ["python", "-m", "unittest"],
        ["python", "-m", "compileall", "-q", "."],
        ["python", "-m", "pyflakes", "."],
    ],
}
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ash", "/bin/sh", "/bin/bash", "busybox", "env"})
SAFE_ENV_KEYS = frozenset(
    {"CI", "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED", "NODE_ENV", "TZ", "LC_ALL", "PYTEST_ADDOPTS"}
)


class SandboxError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def get_backend() -> SandboxBackend:
    """The configured backend; RuntimeUnavailable when sandbox execution is disabled (fail closed)."""
    s = get_settings()
    if s.sandbox_backend == "fake":
        from .fake_backend import FakeBackend

        return FakeBackend()
    if s.sandbox_backend == "docker":
        from .docker_backend import DockerBackend

        return DockerBackend(binary=s.sandbox_docker_binary, runtime=s.sandbox_oci_runtime, profile=s.sandbox_isolation)
    raise RuntimeUnavailable("SANDBOX_DISABLED", "Sandbox execution is not configured on this server.")


@dataclass(frozen=True)
class ExecutionRequest:
    workspace_id: str
    workspace_revision: str
    image: str
    command: tuple[str, ...]
    purpose: str
    outputs: tuple[dict[str, Any], ...] = ()
    working_dir: str | None = None
    environment: tuple[tuple[str, str], ...] = ()
    limits: tuple[tuple[str, int], ...] = ()
    network: str = "none"

    def run_input(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "workspace_revision": self.workspace_revision,
            "image": self.image,
            "command": list(self.command),
            "purpose": self.purpose,
            "outputs": list(self.outputs),
            "working_dir": self.working_dir,
            "environment": dict(self.environment),
            "limits": dict(self.limits),
            "network": self.network,
        }


def default_limits(overrides: dict[str, int]) -> ResourceLimits:
    base = {
        "wall_clock_seconds": 600,
        "cpu_millicores": 1000,
        "memory_mib": 1024,
        "max_processes": 256,
        "disk_mib": 512,
        "max_output_bytes": 50 * 1024 * 1024,
    }
    unknown = set(overrides) - set(base)
    if unknown:
        raise SandboxError("INVALID_LIMITS", f"Unknown limits: {sorted(unknown)}", 422)
    try:
        return ResourceLimits(**{**base, **overrides})
    except ValueError as exc:
        raise SandboxError("INVALID_LIMITS", f"Invalid resource limits: {exc}", 422) from None


def validate_request(req: ExecutionRequest) -> None:
    images = get_settings().sandbox_images
    if req.image not in images:
        raise SandboxError("IMAGE_NOT_ALLOWED", "Only curated, digest-pinned images may be used.", 422)
    if req.network != "none":
        raise SandboxError(
            "NETWORK_POLICY_UNSUPPORTED",
            "Network access is not available to sandbox jobs (deny by default; no egress proxy).",
            422,
        )
    if not req.command or any(not isinstance(a, str) or "\x00" in a for a in req.command):
        raise SandboxError("INVALID_COMMAND", "The command must be a non-empty argument array.", 422)
    bad_env = [k for k, _ in req.environment if k not in SAFE_ENV_KEYS]
    if bad_env:
        raise SandboxError("ENV_NOT_ALLOWED", f"Environment variables not on the allowlist: {bad_env}", 422)


def approval_reasons(db: Session, req: ExecutionRequest, workspace: SandboxWorkspace) -> list[str]:
    reasons = []
    if req.command[0] in SHELLS or req.command[0].rsplit("/", 1)[-1] in SHELLS:
        reasons.append("shell_command")
    if req.purpose == "install":
        reasons.append("dependency_installation")
    if list(req.command) not in TEMPLATES.get(req.image, []):
        reasons.append("command_outside_templates")
    prior = db.execute(
        select(SandboxJob.id)
        .where(
            SandboxJob.workspace_id == workspace.id,
            SandboxJob.approved_spec_sha256.is_not(None),
            SandboxJob.status == "completed",
        )
        .limit(1)
    ).first()
    if prior is None:
        reasons.append("initial_execution")
    return reasons


def build_spec(
    *, job_id: str, run_id: str, task_id: str, workspace: SandboxWorkspace, req: ExecutionRequest, profile: str
) -> SandboxJobSpec:
    limits = default_limits(dict(req.limits))
    outputs = [OutputSpec(**o) for o in req.outputs]
    return SandboxJobSpec(
        schema_version="1.1",
        job_id=job_id,
        organization_id=workspace.organization_id,
        project_id=workspace.project_id,
        run_id=run_id,
        task_id=task_id,
        image={"reference": get_settings().sandbox_images[req.image]},
        command=list(req.command),
        environment=dict(req.environment),
        outputs=outputs,
        limits=limits,
        workspace={"workspace_id": workspace.id, "revision_sha256": req.workspace_revision},
        snapshot_id=workspace.snapshot_id,
        runtime_profile=profile,
        purpose=req.purpose,
        working_dir=req.working_dir,
        correlation_id=run_id,
    )


def spec_hash(spec: dict[str, Any]) -> str:
    return sha256_hex(spec)


# ── concurrency slots ───────────────────────────────────────────────────────


def acquire_slots(db: Session, job: SandboxJob) -> bool:
    s = get_settings()
    held = db.execute(select(SandboxSlot).where(SandboxSlot.job_id == job.id)).scalars().all()
    if len(held) == 2:
        return True
    for scope_type, scope_id, limit in (
        ("project", job.project_id, s.sandbox_max_concurrent_per_project),
        ("organization", job.organization_id, s.sandbox_max_concurrent_per_org),
    ):
        if any(h.scope_type == scope_type for h in held):
            continue
        acquired = False
        for slot in range(limit):
            try:
                with db.begin_nested():
                    db.add(
                        SandboxSlot(
                            scope_type=scope_type,
                            scope_id=scope_id,
                            slot=slot,
                            job_id=job.id,
                            acquired_at=datetime.now(UTC),
                        )
                    )
                    db.flush()
                acquired = True
                break
            except IntegrityError:
                continue
        if not acquired:
            db.execute(delete(SandboxSlot).where(SandboxSlot.job_id == job.id))
            return False
    return True


def release_slots(db: Session, job_id: str) -> None:
    db.execute(delete(SandboxSlot).where(SandboxSlot.job_id == job_id))


# ── collection ──────────────────────────────────────────────────────────────


@dataclass
class Collected:
    exit_code: int | None
    stdout: bytes
    stderr: bytes
    stdout_bytes: int
    stderr_bytes: int
    outputs: list[tuple[str, bytes, OutputSpec]]
    dropped: list[str]


def parse_result(result_tar: bytes, spec: SandboxJobSpec) -> Collected:
    """Safe parsing of the sandbox's result stream: the same hardened reader as repository archives."""
    s = get_settings()
    limits = ArchiveLimits(
        max_archive_bytes=spec.limits.max_output_bytes + 2 * s.sandbox_max_log_bytes + 2 * 1024 * 1024,
        max_entries=s.sandbox_max_artifacts + 10,
        max_entry_bytes=spec.limits.max_output_bytes,
        max_total_bytes=spec.limits.max_output_bytes + 2 * s.sandbox_max_log_bytes + 1024 * 1024,
        max_ratio=1000,
    )
    try:
        entries = read_archive(result_tar, limits, strip_root=False)  # layout is fixed: never strip
    except ArchiveError as exc:
        raise SandboxError(f"UNSAFE_OUTPUT_{exc.code}", f"The job's output was rejected: {exc.message}") from None
    by_path = {e.path: e for e in entries}

    def meta(name: str) -> bytes:
        e = by_path.get(f".bs/{name}")
        return e.data or b"" if e else b""

    def as_int(raw: bytes) -> int | None:
        try:
            return int(raw.decode().strip())
        except ValueError:
            return None

    outputs, dropped = [], []
    for e in entries:
        if not e.path.startswith("out/"):
            continue
        rel = e.path[len("out/") :]
        match = next((o for o in spec.outputs if rel == o.path or rel.startswith(o.path + "/")), None)
        if match is None or e.data is None or len(e.data) > match.max_bytes:
            dropped.append(rel)
            continue
        outputs.append((rel, e.data, match))
    if len(outputs) > s.sandbox_max_artifacts:
        raise SandboxError("TOO_MANY_OUTPUTS", "The job produced more output files than allowed.")
    return Collected(
        as_int(meta("exit")),
        meta("stdout"),
        meta("stderr"),
        as_int(meta("stdout_bytes")) or 0,
        as_int(meta("stderr_bytes")) or 0,
        sorted(outputs, key=lambda o: o[0]),
        sorted(dropped),
    )


def register_outputs(
    db: Session, job: SandboxJob, collected: Collected, *, task_id: str, attempt: int
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    common = {
        "job_id": job.id,
        "workspace_id": job.workspace_id,
        "workspace_revision": job.workspace_revision_sha256,
        "spec_sha256": job.spec_sha256,
        "image": job.image_ref,
        "collected_at": now,
    }

    def reg(kind: str, name: str, data: bytes, media: str, extra: dict[str, Any]) -> str:
        return artifacts.register(
            db,
            organization_id=job.organization_id,
            project_id=job.project_id,
            artifact_type=kind,
            name=name,
            data=data,
            media_type=media,
            run_id=job.run_id,
            task_id=task_id,
            attempt_number=attempt,
            metadata={**common, **extra},
            created_by=job.created_by,
        ).id

    stdout_id = reg(
        "sandbox_log",
        f"sandbox-{job.id}-stdout.txt",
        collected.stdout,
        "text/plain",
        {
            "stream": "stdout",
            "total_bytes": collected.stdout_bytes,
            "truncated": collected.stdout_bytes > len(collected.stdout),
        },
    )
    stderr_id = reg(
        "sandbox_log",
        f"sandbox-{job.id}-stderr.txt",
        collected.stderr,
        "text/plain",
        {
            "stream": "stderr",
            "total_bytes": collected.stderr_bytes,
            "truncated": collected.stderr_bytes > len(collected.stderr),
        },
    )
    output_ids = [
        reg("sandbox_output", f"sandbox-{job.id}/{rel}", data, spec.media_type, {"path": rel})
        for rel, data, spec in collected.outputs
    ]
    return {"stdout": stdout_id, "stderr": stderr_id, "outputs": output_ids}


def result_summary_bytes(job: SandboxJob, collected: Collected) -> bytes:
    return json.dumps(
        {"job_id": job.id, "exit_code": collected.exit_code, "dropped_outputs": collected.dropped}, sort_keys=True
    ).encode()


def tar_listing(data: bytes) -> list[str]:
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        return sorted(m.name for m in tf.getmembers())


# ── reconciliation ──────────────────────────────────────────────────────────


def reconcile(db: Session, backend: SandboxBackend, *, project_id: str | None = None) -> dict[str, Any]:
    """
    Removes runtime resources that no live job owns (orphans), fails jobs whose
    Boom task is no longer in flight, frees their slots and expires workspaces.
    """
    from src.boom.engine import states
    from src.boom.engine.models import Task

    report: dict[str, Any] = {"orphans_removed": [], "jobs_failed": [], "workspaces_expired": [], "slots_freed": 0}
    for res in backend.managed_resources(project_id):
        job = db.get(SandboxJob, res.job_id)
        task = (
            db.execute(select(Task).where(Task.run_id == job.run_id, Task.key == "execute")).scalar_one_or_none()
            if job
            else None
        )
        live = (
            job is not None
            and job.status not in TERMINAL_JOB_STATES
            and task is not None
            and task.status in states.IN_FLIGHT
        )
        if not live:
            backend.remove(res)
            report["orphans_removed"].append(res.name)
    stmt = select(SandboxJob).where(SandboxJob.status.in_(("preparing", "running", "collecting", "cancelling")))
    if project_id:
        stmt = stmt.where(SandboxJob.project_id == project_id)
    for job in db.execute(stmt).scalars():
        task = db.execute(select(Task).where(Task.run_id == job.run_id, Task.key == "execute")).scalar_one_or_none()
        if task is None or task.status not in (
            *states.IN_FLIGHT,
            states.READY,
            states.RETRY_WAIT,
            states.PENDING,
            states.WAITING_APPROVAL,
        ):
            job.status, job.failure_code = "failed", "LOST"
            job.failure_message = "The execution was interrupted and could not be confirmed; resources were removed."
            job.cleanup_status = "done" if backend.cleanup(job.id) else "failed"
            report["jobs_failed"].append(job.id)
    terminal = select(SandboxJob.id).where(SandboxJob.status.in_(TERMINAL_JOB_STATES))
    freed = db.execute(delete(SandboxSlot).where(SandboxSlot.job_id.in_(terminal)))
    report["slots_freed"] = freed.rowcount or 0
    ws_stmt = select(SandboxWorkspace).where(SandboxWorkspace.status == "active")
    if project_id:
        ws_stmt = ws_stmt.where(SandboxWorkspace.project_id == project_id)
    now = datetime.now(UTC)
    for ws in db.execute(ws_stmt).scalars():
        expires = ws.expires_at.replace(tzinfo=UTC) if ws.expires_at.tzinfo is None else ws.expires_at
        if expires <= now:
            ws.status = "expired"
            report["workspaces_expired"].append(ws.id)
    return report
