"""
Sandbox workspaces (Phase 6): tenant-scoped, writable copies of immutable
Phase 5 snapshots.

- Creating a workspace copies the snapshot's file *references* (content stays
  in the content-addressed, per-project blob store). The snapshot is never
  modified; edits create new blobs and new workspace file rows.
- The revision hash (canonical hash of sorted path -> sha256) identifies the
  exact content; every edit changes it, which invalidates approvals bound to
  an older revision.
- Paths supplied by users or agents go through the same strict validator as
  archive entries (relative, no '..', no control characters, bounded).
- Materialization re-reads every blob through the verifying blob store, so a
  tampered file aborts the job instead of being executed.
"""

import io
import tarfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.config import get_settings
from src.intelligence.contracts import sha256_hex
from src.project_intel.archive import ArchiveError, safe_path
from src.project_intel.models import RepositorySnapshot, SnapshotFile
from src.project_intel.service import BlobStore, ImportFailure

from .models import SandboxWorkspace, SandboxWorkspaceFile

MAX_WRITE_BYTES = 1024 * 1024


class WorkspaceError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def checked_path(path: str) -> str:
    try:
        return safe_path(path)
    except ArchiveError as exc:
        raise WorkspaceError("UNSAFE_PATH", exc.message, 422) from None


def revision_hash(files: list[tuple[str, str]]) -> str:
    return sha256_hex({"schema": "buildsphere.workspace-revision/1", "files": sorted(files)})


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def create_from_snapshot(
    db: Session, *, organization_id: str, project_id: str, snapshot_id: str, actor_id: str | None
) -> SandboxWorkspace:
    snap = db.get(RepositorySnapshot, snapshot_id)
    if snap is None or snap.project_id != project_id or snap.organization_id != organization_id:
        raise WorkspaceError("SNAPSHOT_NOT_FOUND", "Snapshot not found in this project.", 404)
    rows = list(
        db.execute(
            select(SnapshotFile)
            .where(SnapshotFile.snapshot_id == snap.id, SnapshotFile.content_status == "stored")
            .order_by(SnapshotFile.path)
        ).scalars()
    )
    files = [(r.path, r.sha256 or "") for r in rows]
    ws = SandboxWorkspace(
        organization_id=organization_id,
        project_id=project_id,
        snapshot_id=snap.id,
        source_manifest_sha256=snap.manifest_sha256,
        revision=1,
        revision_sha256=revision_hash(files),
        status="active",
        file_count=len(rows),
        total_bytes=sum(r.size_bytes for r in rows),
        expires_at=_now() + timedelta(hours=get_settings().sandbox_workspace_ttl_hours),
        created_by=actor_id,
    )
    db.add(ws)
    db.flush()
    db.bulk_insert_mappings(
        SandboxWorkspaceFile.__mapper__,
        [
            {
                "workspace_id": ws.id,
                "path": r.path,
                "sha256": r.sha256,
                "size_bytes": r.size_bytes,
                "origin": "snapshot",
                "revision": 1,
            }
            for r in rows
        ],
    )
    return ws


def ensure_usable(ws: SandboxWorkspace) -> None:
    if ws.status != "active":
        raise WorkspaceError("WORKSPACE_NOT_ACTIVE", f"The workspace is {ws.status}.")
    if _aware(ws.expires_at) <= _now():
        raise WorkspaceError("WORKSPACE_EXPIRED", "The workspace has expired.")


def files_of(db: Session, ws: SandboxWorkspace) -> list[SandboxWorkspaceFile]:
    return list(
        db.execute(
            select(SandboxWorkspaceFile)
            .where(SandboxWorkspaceFile.workspace_id == ws.id)
            .order_by(SandboxWorkspaceFile.path)
        ).scalars()
    )


def _bump(db: Session, ws: SandboxWorkspace) -> None:
    files = files_of(db, ws)
    ws.revision += 1
    ws.revision_sha256 = revision_hash([(f.path, f.sha256) for f in files])
    ws.file_count, ws.total_bytes = len(files), sum(f.size_bytes for f in files)
    ws.updated_at = _now()


def read_file(db: Session, ws: SandboxWorkspace, path: str, max_bytes: int = 256 * 1024) -> bytes:
    row = db.get(SandboxWorkspaceFile, (ws.id, checked_path(path)))
    if row is None:
        raise WorkspaceError("FILE_NOT_FOUND", "No such file in the workspace.", 404)
    if row.size_bytes > max_bytes:
        raise WorkspaceError("FILE_TOO_LARGE", f"The file exceeds {max_bytes} bytes.", 413)
    try:
        return BlobStore(ws.organization_id, ws.project_id).get(row.sha256, max_bytes)
    except ImportFailure as exc:
        raise WorkspaceError(exc.code, exc.message) from None


def write_file(db: Session, ws: SandboxWorkspace, path: str, data: bytes) -> SandboxWorkspaceFile:
    ensure_usable(ws)
    clean = checked_path(path)
    if len(data) > MAX_WRITE_BYTES:
        raise WorkspaceError("FILE_TOO_LARGE", f"Writes are limited to {MAX_WRITE_BYTES} bytes.", 413)
    settings = get_settings()
    row = db.get(SandboxWorkspaceFile, (ws.id, clean))
    if row is None and ws.file_count + 1 > settings.pi_max_files:
        raise WorkspaceError("TOO_MANY_FILES", "The workspace file limit is reached.", 413)
    if ws.total_bytes - (row.size_bytes if row else 0) + len(data) > settings.pi_max_snapshot_bytes:
        raise WorkspaceError("WORKSPACE_TOO_LARGE", "The workspace size limit is reached.", 413)
    sha = BlobStore(ws.organization_id, ws.project_id).put(data)
    if row is None:
        row = SandboxWorkspaceFile(
            workspace_id=ws.id, path=clean, sha256=sha, size_bytes=len(data), origin="written", revision=ws.revision + 1
        )
        db.add(row)
    else:
        row.sha256, row.size_bytes, row.origin, row.revision = sha, len(data), "written", ws.revision + 1
    db.flush()
    _bump(db, ws)
    return row


def delete_file(db: Session, ws: SandboxWorkspace, path: str) -> None:
    ensure_usable(ws)
    row = db.get(SandboxWorkspaceFile, (ws.id, checked_path(path)))
    if row is None:
        raise WorkspaceError("FILE_NOT_FOUND", "No such file in the workspace.", 404)
    db.delete(row)
    db.flush()
    _bump(db, ws)


@dataclass(frozen=True)
class MaterializedInput:
    tar: bytes
    manifest: list[dict[str, object]]
    revision_sha256: str


def materialize(db: Session, ws: SandboxWorkspace) -> MaterializedInput:
    """Builds the read-only input tarball from verified blobs; refuses tampered or mismatched content."""
    files = files_of(db, ws)
    revision = revision_hash([(f.path, f.sha256) for f in files])
    if revision != ws.revision_sha256:
        raise WorkspaceError("WORKSPACE_INTEGRITY_FAILED", "The workspace manifest does not match its revision.")
    blobs = BlobStore(ws.organization_id, ws.project_id)
    limit = get_settings().pi_max_file_bytes * 2 + MAX_WRITE_BYTES
    buf = io.BytesIO()
    manifest = []
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for f in files:
            try:
                data = blobs.get(f.sha256, limit)
            except ImportFailure as exc:
                raise WorkspaceError(exc.code, f"{f.path}: {exc.message}") from None
            info = tarfile.TarInfo(checked_path(f.path))
            info.size, info.mode, info.mtime, info.uid, info.gid = len(data), 0o644, 0, 0, 0
            tf.addfile(info, io.BytesIO(data))  # regular files only: no links, devices or directories from input
            manifest.append({"path": f.path, "sha256": f.sha256, "size": f.size_bytes})
    return MaterializedInput(buf.getvalue(), manifest, revision)


def count_for_project(db: Session, project_id: str) -> int:
    return int(db.execute(select(func.count()).where(SandboxWorkspace.project_id == project_id)).scalar_one())
