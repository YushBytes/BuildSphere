"""
Artifact registry and content-addressed blob store.

Storage: orgs/<org>/projects/<project>/artifacts/<sha[:2]>/<sha256> under
WORKSPACE_ROOT, written atomically and never through links (see
src/platform/workspace.py). Identical content in a project is stored once.
Blobs are scoped to a project, so tenants never share files.

Registration is idempotent per (task_id, name): an at-least-once task that
re-runs with the same content gets the existing record back; different
content under the same task and name is a conflict. Reads re-hash the
content and refuse it on mismatch (ArtifactIntegrityError).
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform.workspace import project_root, read_file_contained, write_content_addressed
from src.security import UnsafePathError

from .models import Artifact

BACKEND = "workspace"
MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
MAX_METADATA_BYTES = 4096


class ArtifactError(Exception):
    pass


class ArtifactConflict(ArtifactError):
    pass


class ArtifactIntegrityError(ArtifactError):
    pass


@dataclass(frozen=True)
class ArtifactContent:
    artifact: Artifact
    data: bytes


def _root() -> Path:
    return Path(get_settings().workspace_root)


def _blob_relative(sha: str) -> str:
    return f"artifacts/{sha[:2]}/{sha}"


def _blob_matches(base: Path, relative: str, sha: str, size: int) -> bool:
    try:
        data = read_file_contained(base, relative, max_bytes=MAX_ARTIFACT_BYTES)
    except (FileNotFoundError, UnsafePathError):
        return False
    return len(data) == size and hashlib.sha256(data).hexdigest() == sha


def register(
    db: Session,
    *,
    organization_id: str,
    project_id: str,
    artifact_type: str,
    name: str,
    data: bytes,
    media_type: str,
    run_id: str | None = None,
    task_id: str | None = None,
    attempt_number: int | None = None,
    metadata: dict | None = None,
    created_by: str | None = None,
) -> Artifact:
    """Stores content and records it. Does not commit; the caller owns the transaction."""
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ArtifactError(f"artifact exceeds {MAX_ARTIFACT_BYTES} bytes")
    meta = metadata or {}
    if len(json.dumps(meta, separators=(",", ":"))) > MAX_METADATA_BYTES:
        raise ArtifactError("artifact metadata is too large")
    sha = hashlib.sha256(data).hexdigest()

    if task_id is not None:
        existing = db.execute(
            select(Artifact).where(Artifact.task_id == task_id, Artifact.name == name)
        ).scalar_one_or_none()
        if existing is not None:
            if existing.sha256 != sha:
                raise ArtifactConflict(f"task {task_id} already registered {name!r} with different content")
            return existing

    base = project_root(_root(), organization_id, project_id)
    relative = _blob_relative(sha)
    if not _blob_matches(base, relative, sha, len(data)):
        write_content_addressed(base, relative, data, sha)  # new content, or repairs a damaged shared blob

    # Version allocation races with concurrent registrations of the same name (two workers importing identical
    # content). Each attempt takes the next free version inside a savepoint; a collision retries with the new
    # maximum instead of failing the task (Phase 12: found by the performance smoke on PostgreSQL).
    for attempt in range(5):
        version = (
            db.execute(
                select(func.max(Artifact.version)).where(Artifact.project_id == project_id, Artifact.name == name)
            ).scalar_one()
            or 0
        ) + 1
        artifact = Artifact(
            organization_id=organization_id,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            attempt_number=attempt_number,
            artifact_type=artifact_type,
            name=name,
            version=version,
            media_type=media_type,
            size_bytes=len(data),
            sha256=sha,
            storage_backend=BACKEND,
            storage_ref=relative,
            metadata_json=meta,
            created_by=created_by,
        )
        try:
            with db.begin_nested():
                db.add(artifact)
                db.flush()
            return artifact
        except IntegrityError as exc:
            if attempt == 4:
                raise ArtifactConflict(f"concurrent registration of {name!r} v{version}; retry") from exc
    raise AssertionError("unreachable")


def read(db: Session, artifact: Artifact) -> ArtifactContent:
    if artifact.storage_backend != BACKEND:
        raise ArtifactError(f"unsupported storage backend {artifact.storage_backend!r}")
    base = project_root(_root(), artifact.organization_id, artifact.project_id)
    try:
        data = read_file_contained(base, artifact.storage_ref, max_bytes=MAX_ARTIFACT_BYTES)
    except FileNotFoundError as exc:
        raise ArtifactIntegrityError(f"content for artifact {artifact.id} is missing") from exc
    except UnsafePathError as exc:
        raise ArtifactIntegrityError(f"content for artifact {artifact.id} is not safely readable") from exc
    if len(data) != artifact.size_bytes or hashlib.sha256(data).hexdigest() != artifact.sha256:
        raise ArtifactIntegrityError(f"content for artifact {artifact.id} failed integrity verification")
    return ArtifactContent(artifact=artifact, data=data)


def verify(db: Session, artifact: Artifact) -> bool:
    try:
        read(db, artifact)
    except ArtifactIntegrityError:
        return False
    return True


def get_for_project(db: Session, project_id: str, artifact_id: str) -> Artifact | None:
    artifact = db.get(Artifact, artifact_id)
    if artifact is None or artifact.project_id != project_id:
        return None
    return artifact


def list_for_project(
    db: Session,
    project_id: str,
    *,
    run_id: str | None = None,
    artifact_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Artifact], int]:
    stmt = select(Artifact).where(Artifact.project_id == project_id)
    if run_id:
        stmt = stmt.where(Artifact.run_id == run_id)
    if artifact_type:
        stmt = stmt.where(Artifact.artifact_type == artifact_type)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Artifact.created_at.desc()).limit(limit).offset(offset)).scalars()
    return list(rows), int(total)
