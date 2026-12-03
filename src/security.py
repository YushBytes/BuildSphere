"""
Filesystem containment helpers.

Every file BuildSphere writes or reads from the workspace on behalf of a
tenant must resolve its target through `contained_path()` (or, for a single
validated directory name, `safe_join()`), so user- or LLM-influenced strings
can never address a file outside the directory it belongs to. Tenant
workspaces are keyed by trusted identifiers (src/platform/workspace.py).

Containment is defence in depth, not an execution sandbox: it does not make
running untrusted code safe (see docs/security/SECURITY_OVERVIEW.md).
Regression tests: tests/test_path_containment.py, tests/test_security.py.
"""
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

_SLUG_RE = re.compile(r"[^a-z0-9]+")

# What a client is allowed to send us as a project directory name.
PROJECT_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{1,100}$")

MAX_RELATIVE_PATH_LENGTH = 500

# Device names Windows treats specially in any directory, with or without
# an extension ("nul.txt" is still the NUL device on Windows).
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


class UnsafePathError(ValueError):
    """A path is absolute, traverses upward, or would escape its root."""


def slugify(name: str, default: str = "project") -> str:
    """
    Converts an arbitrary string (e.g. a business name) into a safe,
    filesystem-friendly slug: lowercase ascii letters, digits, and hyphens.
    """
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug or default


def safe_join(root: Path, relative: str) -> Path:
    """
    Joins `relative` onto `root` and guarantees the result stays inside
    `root`. Raises ValueError on absolute paths, traversal attempts, or
    any other escape.
    """
    if not relative or not PROJECT_SLUG_RE.match(relative):
        raise ValueError(f"Invalid project directory name: {relative!r}")

    root = root.resolve()
    candidate = (root / relative).resolve()

    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Path escapes workspace root: {relative!r}")

    return candidate


def validate_relative_path(relative: str) -> PurePosixPath:
    """
    Validates a project-relative file path using the strictest of Windows
    and POSIX semantics, independent of the host OS:

    - rejects empty paths, NUL bytes, and over-long paths;
    - treats both '/' and '\\' as separators (so '..\\x' is caught on POSIX);
    - rejects absolute paths, drive letters, UNC paths, and any ':' (which
      also blocks NTFS alternate data streams);
    - rejects '.', '..', and empty segments;
    - rejects Windows reserved device names and trailing dots/spaces, which
      Windows silently strips (so 'a..' could alias 'a').

    Returns the normalized POSIX-style relative path.
    """
    if not isinstance(relative, str) or not relative:
        raise UnsafePathError("Path must be a non-empty string.")
    if len(relative) > MAX_RELATIVE_PATH_LENGTH:
        raise UnsafePathError("Path is too long.")
    if "\x00" in relative:
        raise UnsafePathError("Path contains a NUL byte.")

    windows_view = PureWindowsPath(relative)
    if windows_view.drive or windows_view.root or PurePosixPath(relative).is_absolute():
        raise UnsafePathError(f"Absolute paths are not allowed: {relative!r}")

    parts = relative.replace("\\", "/").split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise UnsafePathError(f"Path traversal or empty segment in: {relative!r}")
        if ":" in part:
            raise UnsafePathError(f"':' is not allowed in path segments: {relative!r}")
        if part != part.rstrip(" ."):
            raise UnsafePathError(f"Trailing dots/spaces are not allowed: {relative!r}")
        if part.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
            raise UnsafePathError(f"Reserved device name in path: {relative!r}")

    return PurePosixPath(*parts)


def contained_path(root: Path, relative: str) -> Path:
    """
    Resolves `relative` under `root` and guarantees the result is strictly
    inside `root`. `resolve()` follows symlinks for every component that
    already exists, so a symlinked directory pointing outside `root` is
    detected and rejected rather than written through.

    Raises UnsafePathError on any violation.
    """
    normalized = validate_relative_path(relative)
    root_resolved = Path(root).resolve()
    candidate = root_resolved.joinpath(*normalized.parts).resolve()

    if candidate == root_resolved or root_resolved not in candidate.parents:
        raise UnsafePathError(f"Path escapes its root directory: {relative!r}")
    return candidate


def ensure_within(root: Path, path: Path) -> Path:
    """Resolves an already-built absolute `path` and verifies it is `root` or inside it."""
    root_resolved = Path(root).resolve()
    resolved = Path(path).resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise UnsafePathError(f"Path escapes its root directory: {str(path)!r}")
    return resolved
