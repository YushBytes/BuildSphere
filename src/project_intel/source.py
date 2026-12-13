"""Bounded source excerpts shared by browsing and project assistance."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import Project
from src.platform.services.errors import NotFoundError
from src.quality.secrets import redact
from src.security import UnsafePathError

from .models import RepositorySnapshot, SnapshotFile
from .service import BlobStore, ImportFailure


class SourceUnavailable(Exception):
    def __init__(self, status: int, code: str, detail: str):
        self.status, self.code, self.detail = status, code, detail


def read_source(db: Session, project: Project, snapshot_id: str, path: str) -> tuple[SnapshotFile, str]:
    """Single content verification/withholding boundary shared by source and search."""
    snapshot = db.get(RepositorySnapshot, snapshot_id)
    if snapshot is None or (snapshot.project_id, snapshot.organization_id) != (project.id, project.organization_id):
        raise NotFoundError("Snapshot not found in this project.")
    record = db.scalar(select(SnapshotFile).where(SnapshotFile.snapshot_id == snapshot.id, SnapshotFile.path == path))
    if record is None:
        raise NotFoundError("File not found in this snapshot.")
    return record, verified_content(project, record)


def verified_content(project: Project, record: SnapshotFile) -> str:
    """Verify an already scoped inventory row without per-file database queries."""
    if record.content_status != "stored" or not record.sha256:
        raise SourceUnavailable(409, "source_unavailable", "Source is unavailable for this inventory entry.")
    max_bytes = 256 * 1024
    if record.size_bytes > max_bytes:
        raise SourceUnavailable(413, "source_too_large", "Source preview is limited to 256 KiB per file.")
    try:
        source = BlobStore(project.organization_id, project.id).get(record.sha256, max_bytes).decode("utf-8")
    except (OSError, ImportFailure, UnicodeError, UnsafePathError):
        raise SourceUnavailable(409, "source_unavailable", "The stored source could not be verified.") from None
    if redact(source) != source:
        raise SourceUnavailable(
            409, "sensitive_source", "Preview is unavailable because the file may contain credentials."
        )
    return source


def excerpt(db: Session, project: Project, snapshot_id: str, path: str, start_line: int) -> dict:
    record, source = read_source(db, project, snapshot_id, path)
    lines = source.splitlines()
    return {
        "path": record.path,
        "sha256": record.sha256,
        "language": record.language,
        "start_line": start_line,
        "total_lines": len(lines),
        "lines": lines[start_line - 1 : start_line + 119],
    }
