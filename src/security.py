"""
Filesystem containment helpers.

Anything that turns user- or LLM-supplied strings into paths on disk must
go through these functions so generated/healed projects can never escape
the configured workspace root.
"""
import re
from pathlib import Path

_SLUG_RE = re.compile(r"[^a-z0-9]+")

# What a client is allowed to send us as a project directory name.
PROJECT_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{1,100}$")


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
