"""
Immutable verification input (Phase 7).

Every quality run evaluates a dedicated *verification workspace*: a copy of
the requested snapshot, or of the requested workspace at the exact requested
revision, made when the run starts. Later edits to the user's workspace never
reach a running verification, and the run keeps pointing at what it verified.

`SourceView` gives static checks the run's files and their texts, read
through the verifying blob store (a tampered blob aborts the check). Secret-
bearing files are listed but never read.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.config import get_settings
from src.project_intel import inventory
from src.project_intel.models import RepositorySnapshot, SnapshotFile
from src.project_intel.service import BlobStore, ImportFailure
from src.sandbox import workspace as workspaces
from src.sandbox.models import SandboxWorkspace, SandboxWorkspaceFile


class InputError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def create_verification_workspace(
    db: Session,
    *,
    organization_id: str,
    project_id: str,
    snapshot_id: str | None,
    workspace_id: str | None,
    workspace_revision: str | None,
    actor_id: str | None,
) -> tuple[SandboxWorkspace, dict[str, Any]]:
    """Freezes the requested input into a private workspace copy; returns it and the input identity."""
    if snapshot_id is not None:
        try:
            ws = workspaces.create_from_snapshot(
                db, organization_id=organization_id, project_id=project_id, snapshot_id=snapshot_id, actor_id=actor_id
            )
        except workspaces.WorkspaceError as exc:
            raise InputError(exc.code, exc.message, exc.status) from None
        snap = db.get(RepositorySnapshot, snapshot_id)
        assert snap is not None
        return ws, {
            "kind": "snapshot",
            "snapshot_id": snap.id,
            "manifest_sha256": snap.manifest_sha256,
            "commit_sha": snap.commit_sha,
            "source_workspace_id": None,
            "revision_sha256": ws.revision_sha256,
        }
    source = db.get(SandboxWorkspace, workspace_id)
    if source is None or source.project_id != project_id or source.organization_id != organization_id:
        raise InputError("WORKSPACE_NOT_FOUND", "Workspace not found in this project.", 404)
    try:
        workspaces.ensure_usable(source)
    except workspaces.WorkspaceError as exc:
        raise InputError(exc.code, exc.message) from None
    if source.revision_sha256 != workspace_revision:
        raise InputError(
            "WORKSPACE_REVISION_MISMATCH",
            "The workspace is at a different revision; request verification of its current revision explicitly.",
        )
    rows = workspaces.files_of(db, source)
    if workspaces.revision_hash([(r.path, r.sha256) for r in rows]) != source.revision_sha256:
        raise InputError("WORKSPACE_INTEGRITY_FAILED", "The workspace manifest does not match its revision.")
    ws = SandboxWorkspace(
        organization_id=organization_id,
        project_id=project_id,
        snapshot_id=source.snapshot_id,
        source_manifest_sha256=source.source_manifest_sha256,
        revision=1,
        revision_sha256=source.revision_sha256,
        status="active",
        file_count=source.file_count,
        total_bytes=source.total_bytes,
        expires_at=datetime.now(UTC) + timedelta(hours=get_settings().sandbox_workspace_ttl_hours),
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
                "origin": r.origin,
                "revision": 1,
            }
            for r in rows
        ],
    )
    snap = db.get(RepositorySnapshot, source.snapshot_id)
    return ws, {
        "kind": "workspace",
        "snapshot_id": source.snapshot_id,
        "manifest_sha256": source.source_manifest_sha256,
        "commit_sha": snap.commit_sha if snap else None,
        "source_workspace_id": source.id,
        "source_workspace_revision": source.revision,
        "revision_sha256": source.revision_sha256,
    }


@dataclass
class SourceFile:
    path: str
    sha256: str | None
    size_bytes: int
    language: str
    category: str
    content_status: str  # stored | secret_excluded | binary | too_large | undecodable


@dataclass
class SourceView:
    workspace_id: str
    revision_sha256: str
    files: list[SourceFile]
    texts: dict[str, str] = field(default_factory=dict)

    def by_path(self) -> dict[str, SourceFile]:
        return {f.path: f for f in self.files}

    def languages(self) -> set[str]:
        return {f.language for f in self.files if f.content_status == "stored"}

    def file_dicts(self) -> list[dict[str, Any]]:
        """The Phase 5 inventory shape, so Phase 5 analyzers are reused unchanged."""
        return [
            {
                "path": f.path,
                "sha256": f.sha256,
                "size_bytes": f.size_bytes,
                "language": f.language,
                "category": f.category,
                "line_count": self.texts[f.path].count("\n") + 1 if f.path in self.texts else None,
                "content_status": f.content_status,
            }
            for f in self.files
        ]


def load(db: Session, workspace_id: str, expected_revision: str, *, read_texts: bool = True) -> SourceView:
    """Re-verifies the frozen input (manifest hash and every blob) and classifies its files."""
    ws = db.get(SandboxWorkspace, workspace_id)
    if ws is None:
        raise InputError("WORKSPACE_NOT_FOUND", "The verification workspace no longer exists.")
    rows = workspaces.files_of(db, ws)
    revision = workspaces.revision_hash([(r.path, r.sha256) for r in rows])
    if revision != ws.revision_sha256 or revision != expected_revision:
        raise InputError("INPUT_INTEGRITY_FAILED", "The verification input does not match the run's revision hash.")
    blobs = BlobStore(ws.organization_id, ws.project_id)
    limit = get_settings().pi_max_file_bytes * 2 + workspaces.MAX_WRITE_BYTES
    files: list[SourceFile] = []
    texts: dict[str, str] = {}
    for r in rows:
        if inventory.excluded_directory(r.path):
            continue
        if inventory.is_secret_bearing(r.path):  # e.g. a .env written into a workspace: listed, never read
            files.append(
                SourceFile(
                    r.path,
                    r.sha256,
                    r.size_bytes,
                    inventory.detect_language(r.path),
                    "configuration",
                    "secret_excluded",
                )
            )
            continue
        data: bytes | None = None
        if read_texts:
            try:
                data = blobs.get(r.sha256, limit)
            except ImportFailure as exc:
                raise InputError(exc.code, f"{r.path}: {exc.message}") from None
        info = inventory.inspect(r.path, data)
        status = info.excluded_reason or "stored"
        files.append(SourceFile(r.path, r.sha256, r.size_bytes, info.language, info.category, status))
        if data is not None and status == "stored":
            texts[r.path] = data.decode("utf-8")
    # Files the snapshot import excluded (secret-bearing names): listed so the secret check can report them.
    for s in db.execute(
        select(SnapshotFile).where(SnapshotFile.snapshot_id == ws.snapshot_id, SnapshotFile.content_status != "stored")
    ).scalars():
        if not any(f.path == s.path for f in files):
            files.append(SourceFile(s.path, None, s.size_bytes, s.language, s.category, s.content_status))
    files.sort(key=lambda f: f.path)
    return SourceView(ws.id, revision, files, texts)
