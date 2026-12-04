"""
Structured patches (Phase 8): deterministic, reviewable, hash-bound.

An edit names a file, an operation (modify | create | delete) and line hunks
whose `old_lines` must match the base content exactly at `start_line`. Built
patches record the base revision, each file's base and new content sha256 and
size, and are applied with `apply_files()`, the same algorithm the in-sandbox
patch harness runs. A patch built for one revision never applies to another:
base hashes are checked before anything changes, and the resulting revision
hash is predicted before application and verified after it.

Only UTF-8 text is supported; binary changes are refused (NOT_SUPPORTED).
"""

import difflib
import hashlib
import json
import posixpath
from dataclasses import dataclass
from typing import Any

from src.intelligence.contracts import sha256_hex
from src.project_intel import inventory
from src.project_intel.archive import ArchiveError, safe_path
from src.sandbox.workspace import revision_hash

from .contracts import SCHEMA_PATCH

MAX_HUNKS_PER_FILE = 50
_FORBIDDEN_PREFIXES = (".git/", ".buildsphere/quality")


class PatchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Limits:
    max_files: int
    max_patch_bytes: int
    max_changed_lines: int


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_path(path: str) -> str:
    """Relative, normalized, no traversal or control characters, not a credential file or VCS metadata."""
    if not isinstance(path, str) or path.startswith(("/", "\\")) or (len(path) > 1 and path[1] == ":"):
        raise PatchError("ABSOLUTE_PATH", f"Absolute paths are not allowed: {str(path)[:200]}")
    try:
        clean = safe_path(path)
    except ArchiveError as exc:
        raise PatchError("UNSAFE_PATH", f"{path[:200]}: {exc.message}") from None
    if clean != path or "\\" in path:
        raise PatchError("UNSAFE_PATH", f"Path is not in canonical form: {path[:200]}")
    if clean.startswith(_FORBIDDEN_PREFIXES) or clean == ".git":
        raise PatchError("FORBIDDEN_PATH", f"{clean} may not be changed by a repair.")
    if inventory.is_secret_bearing(clean):
        raise PatchError("FORBIDDEN_PATH", f"{clean} is a credential-bearing file and may not be changed.")
    return clean


def _text(data: bytes, path: str) -> str:
    if b"\x00" in data:
        raise PatchError("BINARY_NOT_SUPPORTED", f"{path} is binary; binary changes are not supported.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise PatchError("BINARY_NOT_SUPPORTED", f"{path} is not UTF-8 text.") from None


def _split(text: str) -> tuple[list[str], str, bool]:
    newline = "\r\n" if "\r\n" in text else "\n"
    trailing = text.endswith(newline)
    lines = text.split(newline) if text else []
    if trailing:
        lines.pop()  # the empty element after the final newline
    return lines, newline, trailing


def _join(lines: list[str], newline: str, trailing: bool) -> str:
    if not lines:
        return ""
    return newline.join(lines) + (newline if trailing else "")


def apply_hunks(text: str, hunks: list[dict[str, Any]], path: str) -> str:
    lines, newline, trailing = _split(text)
    spans = sorted(((int(h["start_line"]), len(h["old_lines"]), h) for h in hunks), key=lambda x: x[0])
    previous_end = 0
    for start, length, _ in spans:
        if start < 1 or start > len(lines) + 1:
            raise PatchError("HUNK_OUT_OF_RANGE", f"{path}: hunk at line {start} is outside the file.")
        if start <= previous_end:
            raise PatchError("OVERLAPPING_HUNKS", f"{path}: hunks overlap at line {start}.")
        previous_end = start + max(length, 1) - 1
    for start, length, h in reversed(spans):
        if lines[start - 1 : start - 1 + length] != list(h["old_lines"]):
            raise PatchError("STALE_BASE", f"{path}: the lines at {start} do not match the base content.")
        lines[start - 1 : start - 1 + length] = list(h["new_lines"])
    if not lines:
        trailing = False
    elif not text:
        trailing = True
    return _join(lines, newline, trailing)


def build(
    base_files: dict[str, str], read: Any, base_revision: str, edits: list[dict[str, Any]], limits: Limits
) -> dict[str, Any]:
    """
    Validates raw edits against the base workspace (path -> sha256 map, `read(path) -> bytes`) and returns the
    normalized patch with hashes and the predicted repaired revision. Raises PatchError.
    """
    if not edits:
        raise PatchError("EMPTY_PATCH", "The proposal changes nothing.")
    if len(edits) > limits.max_files:
        raise PatchError("TOO_MANY_FILES", f"The patch changes {len(edits)} files; the limit is {limits.max_files}.")
    seen: set[str] = set()
    files: list[dict[str, Any]] = []
    changed_lines = 0
    new_manifest = dict(base_files)
    for e in edits:
        path = checked_path(e.get("path", ""))
        if path in seen:
            raise PatchError("DUPLICATE_FILE", f"{path} appears more than once in the patch.")
        seen.add(path)
        op = e.get("op", "modify")
        reason = str(e.get("reason") or "")[:1000]
        if op == "create":
            if path in base_files:
                raise PatchError("FILE_EXISTS", f"{path} already exists; use modify.")
            if any(path.startswith(p + "/") for p in base_files) or any(p.startswith(path + "/") for p in base_files):
                raise PatchError("PATH_CONFLICT", f"{path} conflicts with an existing file or directory.")
            content = str(e.get("content", ""))
            data = content.encode("utf-8")
            _text(data, path)
            new_sha = _sha(data)
            changed_lines += content.count("\n") + 1
            files.append(
                {
                    "path": path,
                    "op": "create",
                    "base_sha256": None,
                    "new_sha256": new_sha,
                    "new_size": len(data),
                    "hunks": [],
                    "content": content,
                    "reason": reason,
                }
            )
            new_manifest[path] = new_sha
            continue
        if path not in base_files:
            raise PatchError("FILE_NOT_FOUND", f"{path} does not exist in the base revision.")
        base_sha = base_files[path]
        if e.get("base_sha256") and e["base_sha256"] != base_sha:
            raise PatchError("STALE_BASE", f"{path} changed since the proposal was generated.")
        base_data = read(path)
        if _sha(base_data) != base_sha:
            raise PatchError("BASE_INTEGRITY_FAILED", f"{path} failed integrity verification.")
        base_text = _text(base_data, path)
        if op == "delete":
            changed_lines += base_text.count("\n") + 1
            files.append(
                {
                    "path": path,
                    "op": "delete",
                    "base_sha256": base_sha,
                    "new_sha256": None,
                    "new_size": 0,
                    "hunks": [],
                    "reason": reason,
                }
            )
            new_manifest.pop(path)
            continue
        if op != "modify":
            raise PatchError("INVALID_OPERATION", f"{path}: unknown operation {op!r}.")
        hunks = []
        for h in e.get("hunks") or []:
            old_lines, new_lines = h.get("old_lines"), h.get("new_lines")
            if (
                not isinstance(old_lines, list)
                or not isinstance(new_lines, list)
                or not all(isinstance(x, str) and "\n" not in x and "\r" not in x for x in old_lines + new_lines)
            ):
                raise PatchError("INVALID_HUNK", f"{path}: hunks need old_lines/new_lines lists of single lines.")
            hunks.append({"start_line": int(h.get("start_line", 0)), "old_lines": old_lines, "new_lines": new_lines})
            changed_lines += max(len(old_lines), len(new_lines))
        if not hunks or len(hunks) > MAX_HUNKS_PER_FILE:
            raise PatchError("INVALID_HUNK", f"{path}: between 1 and {MAX_HUNKS_PER_FILE} hunks are required.")
        new_text = apply_hunks(base_text, hunks, path)
        if new_text == base_text:
            raise PatchError("NO_CHANGE", f"{path}: the hunks change nothing.")
        new_data = new_text.encode("utf-8")
        files.append(
            {
                "path": path,
                "op": "modify",
                "base_sha256": base_sha,
                "new_sha256": _sha(new_data),
                "new_size": len(new_data),
                "hunks": hunks,
                "reason": reason,
            }
        )
        new_manifest[path] = _sha(new_data)
    if changed_lines > limits.max_changed_lines:
        raise PatchError(
            "PATCH_TOO_LARGE", f"{changed_lines} changed lines exceed the limit of {limits.max_changed_lines}."
        )
    patch = {
        "schema": SCHEMA_PATCH,
        "base_revision_sha256": base_revision,
        "files": sorted(files, key=lambda f: str(f["path"])),
    }
    size = len(json.dumps(patch, sort_keys=True))
    if size > limits.max_patch_bytes:
        raise PatchError("PATCH_TOO_LARGE", f"The patch is {size} bytes; the limit is {limits.max_patch_bytes}.")
    expected = revision_hash(sorted(new_manifest.items()))
    return {
        "patch": patch,
        "patch_sha256": sha256_hex(patch),
        "expected_revision_sha256": expected,
        "changed_lines": changed_lines,
        "bytes": size,
    }


def apply_files(base: dict[str, bytes], patch: dict[str, Any]) -> dict[str, bytes | None]:
    """Pure application: path -> new bytes (None = deleted). Verifies base and result hashes."""
    out: dict[str, bytes | None] = {}
    for f in patch["files"]:
        path = checked_path(f["path"])
        if f["op"] == "create":
            data = f["content"].encode("utf-8")
        else:
            current = base.get(path)
            if current is None or _sha(current) != f["base_sha256"]:
                raise PatchError("STALE_BASE", f"{path} does not match the patch's base hash.")
            if f["op"] == "delete":
                out[path] = None
                continue
            data = apply_hunks(_text(current, path), f["hunks"], path).encode("utf-8")
        if _sha(data) != f["new_sha256"]:
            raise PatchError("RESULT_MISMATCH", f"{path}: the result does not match the expected hash.")
        out[path] = data
    return out


def unified_diff(path: str, before: bytes | None, after: bytes | None) -> str:
    a = (before or b"").decode("utf-8", "replace").splitlines(keepends=True)
    b = (after or b"").decode("utf-8", "replace").splitlines(keepends=True)
    return "".join(
        difflib.unified_diff(
            a,
            b,
            fromfile=f"a/{path}" if before is not None else "/dev/null",
            tofile=f"b/{path}" if after is not None else "/dev/null",
            n=3,
        )
    )[:200_000]


def line_map(patch: dict[str, Any]) -> dict[str, Any]:
    """Per-file mapping from base line numbers to repaired line numbers (None: the line was replaced)."""
    maps: dict[str, Any] = {}
    for f in patch["files"]:
        if f["op"] == "delete":
            maps[f["path"]] = "deleted"
        elif f["op"] == "modify":
            maps[f["path"]] = [
                (h["start_line"], len(h["old_lines"]), len(h["new_lines"]))
                for h in sorted(f["hunks"], key=lambda h: h["start_line"])
            ]
    return maps


def map_line(maps: dict[str, Any], path: str | None, line: int | None) -> int | None | str:
    """The repaired line for a base (path, line); 'unchanged' for files the patch does not touch."""
    if path is None or path not in maps:
        return "unchanged"
    spans = maps[path]
    if spans == "deleted" or line is None:
        return None
    offset = 0
    for start, old_len, new_len in spans:
        if line < start:
            break
        if line < start + old_len:
            return None
        offset += new_len - old_len
    return line + offset


def directory_of(path: str) -> str:
    return posixpath.dirname(path)
