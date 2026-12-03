"""
Tenant workspaces and safe file I/O.

Layout under WORKSPACE_ROOT (only trusted, validated UUIDs become path
components — never project names, business names or other user input):

    orgs/<organization_id>/projects/<project_id>/runs/<run_id>/     task working files
    orgs/<organization_id>/projects/<project_id>/artifacts/<sha[:2]>/<sha256>   artifact blobs

Writes are atomic and never follow links: the target is resolved with
`contained_path`, an existing symlink or hardlinked (st_nlink > 1) target
is refused, the data goes to a fresh temporary file in the same directory
(O_CREAT | O_EXCL), and `os.replace` swaps it into place. Replacing the
directory entry means content is never written *through* a link into a file
outside the workspace.

Residual risk (documented in SECURITY_OVERVIEW): a process that can modify
the workspace concurrently could still race the checks (TOCTOU). None of
this is an execution sandbox; untrusted code must not run in the API or
worker processes.
"""

import os
import re
import secrets
from pathlib import Path

from src.security import UnsafePathError, contained_path, ensure_within

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _uuid(value: str, what: str) -> str:
    if not isinstance(value, str) or not _UUID.match(value):
        raise UnsafePathError(f"{what} must be a lowercase UUID")
    return value


def project_root(root: Path, organization_id: str, project_id: str) -> Path:
    path = (
        Path(root) / "orgs" / _uuid(organization_id, "organization_id") / "projects" / _uuid(project_id, "project_id")
    )
    return ensure_within(Path(root), path)


def run_workspace(root: Path, organization_id: str, project_id: str, run_id: str) -> Path:
    path = project_root(root, organization_id, project_id) / "runs" / _uuid(run_id, "run_id")
    return ensure_within(Path(root), path)


def _refuse_links(target: Path) -> None:
    if target.is_symlink():
        raise UnsafePathError(f"Refusing to use a symlink: {target.name!r}")
    if target.exists() and target.stat().st_nlink > 1:
        raise UnsafePathError(f"Refusing to use a hardlinked file: {target.name!r}")


def write_file_atomic(base: Path, relative: str, data: bytes) -> Path:
    """Writes `data` to base/relative atomically; returns the final path."""
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    target = contained_path(base, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    ensure_within(base, target.parent)
    _refuse_links(target)

    tmp = target.parent / f".tmp-{secrets.token_hex(8)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        ensure_within(base, target.parent)  # re-check after the write, before publishing it
        os.replace(tmp, target)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise
    return target


def read_file_contained(base: Path, relative: str, *, max_bytes: int) -> bytes:
    target = contained_path(Path(base), relative)
    _refuse_links(target)
    size = target.stat().st_size
    if size > max_bytes:
        raise UnsafePathError(f"File exceeds {max_bytes} bytes")
    return target.read_bytes()
