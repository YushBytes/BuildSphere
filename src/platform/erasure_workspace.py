"""Project workspace quarantine used by a quiesced erasure worker.

Both paths stay below one organization. The caller must hold exclusive
erasure ownership and fence project writers before calling either operation.
"""

import os
import re
import shutil
import stat
from pathlib import Path
from uuid import UUID

from src.security import UnsafePathError


def _directories(root: Path, organization_id: UUID, project_id: UUID, operation_id: UUID) -> tuple[Path, Path]:
    root = root.resolve(strict=True)
    parent = root / "orgs" / str(organization_id) / "projects"
    source = parent / str(project_id)
    quarantine = parent / f".erasure-{project_id}-{operation_id}"
    for path in (parent.parent.parent, parent.parent, parent, source, quarantine):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or path.resolve(strict=True) != path
        ):
            raise UnsafePathError("Project erasure paths must be ordinary contained directories.")
    return source, quarantine


def quarantine_workspace(root: Path, organization_id: UUID, project_id: UUID, operation_id: UUID) -> bool:
    """Detach the workspace atomically. Return whether a quarantine exists."""
    source, quarantine = _directories(root, organization_id, project_id, operation_id)
    if quarantine.exists():
        if source.exists():
            raise UnsafePathError("A workspace and quarantine both exist. Check for active writers before resuming.")
        return True
    if not source.exists():
        return False
    os.rename(source, quarantine)
    return True


def purge_quarantine(root: Path, organization_id: UUID, project_id: UUID, operation_id: UUID) -> None:
    """Unlink the quarantined directory. Repeated calls are safe after a partial removal."""
    source, quarantine = _directories(root, organization_id, project_id, operation_id)
    if source.exists():
        raise UnsafePathError("The project workspace reappeared. Erasure stopped before deleting the quarantine.")
    if quarantine.exists():
        mounts = Path("/proc/self/mountinfo")
        if mounts.exists():
            with mounts.open(encoding="utf-8", errors="surrogateescape") as records:
                for record in records:
                    field = record.split()[4]
                    mount = Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field))
                    if mount.is_relative_to(quarantine):
                        raise UnsafePathError("The quarantine contains a mounted filesystem. Detach it before erasure.")
        shutil.rmtree(quarantine)
