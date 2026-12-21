"""Recoverable erasure for an isolated maintenance operator.

Run only with API replicas and workers stopped. The receipt fences new
authorized requests, but host maintenance is needed to drain requests already
in progress and to enumerate runtime resources on the owning Docker daemon.
"""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform.erasure_inventory import inventory
from src.platform.erasure_workspace import purge_quarantine, quarantine_workspace
from src.platform.models import Project, ProjectErasure
from src.platform.secrets.models import PlatformSecret
from src.platform.secrets.stores import SecretStoreError, get_store
from src.platform.services import audit
from src.platform.services.errors import ConflictError, NotFoundError
from src.platform.usage.models import UsageLedgerEntry
from src.sandbox.docker_backend import DockerBackend


def advance(db: Session, operation: UUID, *, maintenance_confirmed: bool = False) -> str:
    """Advance one durable step. A failed external operation never advances the receipt."""
    if not maintenance_confirmed:
        raise ConflictError("Stop project writers and explicitly confirm exclusive maintenance first.")
    row = db.scalar(select(ProjectErasure).where(ProjectErasure.id == str(operation)).with_for_update())
    if not row:
        raise NotFoundError("Erasure receipt not found.")
    if row.stage == "completed":
        return row.stage
    org, project_id = UUID(row.organization_id), UUID(row.target_project_id)
    settings = get_settings()
    root = Path(settings.workspace_root)
    if row.stage == "database-erased":
        if db.get(Project, str(project_id)) is not None:
            raise ConflictError("The project row reappeared. Reconcile restored data before resuming erasure.")
        purge_quarantine(root, org, project_id, operation)
        row.stage = "completed"
        row.completed_at = datetime.now(UTC)
        audit.record(
            db,
            action="project.erased",
            resource_type="project_erasure",
            resource_id=row.id,
            organization_id=row.organization_id,
            user_id=row.requested_by,
        )
        db.commit()
        return row.stage
    if row.stage != "fenced":
        raise ConflictError("Unexpected erasure state.")
    project = db.get(Project, str(project_id))
    if not project or project.organization_id != str(org) or not project.is_archived:
        raise ConflictError("The archived project no longer matches the erasure receipt.")
    report = inventory(db, project)
    if report["missing_schema_tables"] or any(report["active_or_unclean_work"].values()):
        raise ConflictError("Project work or schema verification is incomplete.")
    counts = report["direct_record_counts"]
    runtime_history = any(
        counts.get(name) for name in ("sandbox_jobs", "pi_preview_sessions", "pi_user_testing_sessions")
    )
    if settings.sandbox_backend == "docker":
        backend = DockerBackend(binary=settings.sandbox_docker_binary)
        for resource in backend.managed_resources(str(project_id), strict=True):
            if resource.project_id != str(project_id):
                raise ConflictError("Runtime resource scope could not be verified.")
            job = UUID(resource.job_id)
            names = (
                {f"bs-job-{job}", f"bs-pop-{job}", f"bs-preview-{job.hex}"}
                if resource.kind == "container"
                else {f"bs-in-{job}"}
            )
            if resource.name not in names:
                raise ConflictError("Unknown project runtime resource. Manual cleanup is required.")
            backend.remove(resource)
        if backend.managed_resources(str(project_id), strict=True):
            raise ConflictError("Project runtime resources remain.")
    elif runtime_history:
        raise ConflictError("Verify cleanup with the owning runtime before erasing runtime history.")
    private_secrets = list(db.scalars(select(PlatformSecret).where(PlatformSecret.project_id == str(project_id))))
    if private_secrets:
        store = get_store()
        for secret in private_secrets:
            if (
                secret.organization_id != str(org)
                or secret.path != f"buildsphere/{org}/{secret.id}"
                or store.name != secret.provider
            ):
                raise ConflictError("A managed secret's provider or ownership could not be verified.")
            shared = db.scalar(
                select(PlatformSecret.id)
                .where(PlatformSecret.path == secret.path, PlatformSecret.id != secret.id)
                .limit(1)
            )
            if shared:
                raise ConflictError("A provider key has another metadata reference.")
        for secret in private_secrets:
            try:
                store.destroy(secret.path)
            except SecretStoreError as error:
                if error.code != "SECRET_NOT_FOUND":
                    raise
    root.mkdir(parents=True, exist_ok=True)
    quarantine_workspace(root, org, project_id, operation)
    db.execute(delete(UsageLedgerEntry).where(UsageLedgerEntry.project_id == str(project_id)))
    db.execute(delete(Project).where(Project.id == str(project_id), Project.organization_id == str(org)))
    if any(inventory(db, project)["direct_record_counts"].values()):
        db.rollback()
        raise ConflictError("The database still has project-attributed rows. Repair references before resuming.")
    row.stage = "database-erased"
    db.commit()
    return row.stage
