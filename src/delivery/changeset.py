"""
Verified change transfer (Phase 9): the exact set of file changes between the
snapshot the work started from (base) and the verified revision (source), checked
against the target branch as it is now.

- Only files the snapshot actually stored are compared; files it excluded
  (credential files, vendored directories, binaries, oversized files) are left
  untouched in the repository, never "deleted".
- A change conflicts when the target branch no longer has the base content for
  that path (someone changed or removed it since the snapshot). Conflicts stop the
  delivery; nothing is overwritten. Unrelated target changes are preserved (the
  commit is built on the target head's tree).
- Paths are validated (traversal, absolute, credential files, .git); symlinks or
  submodules at or above a target path are refused; binary content is not
  supported; secret-like values block the transfer; deletions need policy permission.
- The changeset hash binds the approval to repository, branch, target head, every
  file operation and content hash, and the commit message.
"""

import difflib
import hashlib
from collections.abc import Callable
from typing import Any

from src.intelligence.contracts import sha256_hex
from src.quality import secrets as qsecrets
from src.recovery.patches import PatchError, checked_path

from .contracts import SCHEMA_CHANGESET
from .providers import TreeEntry, git_blob_sha

MAX_DIFF = 200_000


def _text(data: bytes) -> str | None:
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def compute(
    *,
    source: dict[str, str],
    base: dict[str, str],
    read: Callable[[str], bytes],
    target_tree: dict[str, TreeEntry],
    policy: dict[str, Any],
    identity: dict[str, Any],
) -> dict[str, Any]:
    """source/base: path -> sha256 of stored content. read: sha256 -> bytes (verified blob store)."""
    files: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    diffs: dict[str, str] = {}
    total_bytes = 0
    symlinks = {p for p, e in target_tree.items() if e.mode in ("120000", "160000")}

    def problem(code: str, path: str, message: str) -> None:
        problems.append({"code": code, "path": path, "message": message})

    paths = sorted(set(source) | set(base))
    for path in paths:
        src_sha, base_sha = source.get(path), base.get(path)
        if src_sha == base_sha:
            continue
        op = "create" if base_sha is None else ("delete" if src_sha is None else "modify")
        try:
            checked_path(path)
        except PatchError as exc:
            problem(exc.code, path, exc.message)
            continue
        parts = path.split("/")
        linked = [p for p in ("/".join(parts[:i]) for i in range(1, len(parts) + 1)) if p in symlinks]
        if linked:
            problem("SYMLINK_IN_TARGET", path, f"{linked[0]} is a symlink or submodule in the target repository.")
            continue
        new_data = read(src_sha) if src_sha else None
        base_data = read(base_sha) if base_sha else None
        if new_data is not None:
            text = _text(new_data)
            if text is None:
                problem("BINARY_NOT_SUPPORTED", path, "Binary content cannot be transferred.")
                continue
            hits = qsecrets.scan_text(path, text)
            if hits:
                problem(
                    "SECRET_DETECTED",
                    path,
                    f"Secret-like value ({hits[0]['evidence']['detector']}) at line "
                    f"{hits[0]['line_start']}; values are never committed.",
                )
                continue
            total_bytes += len(new_data)
        if op == "delete" and not policy.get("allow_deletions"):
            problem(
                "DELETIONS_NOT_ALLOWED", path, "The revision deletes this file; the policy does not allow deletions."
            )
            continue
        current = target_tree.get(path)
        base_git = git_blob_sha(base_data) if base_data is not None else None
        new_git = git_blob_sha(new_data) if new_data is not None else None
        target_git = current.sha if current else None
        if target_git == new_git:
            files.append(
                {
                    "path": path,
                    "op": op,
                    "status": "already_applied",
                    "base_git_sha": base_git,
                    "new_git_sha": new_git,
                    "new_sha256": src_sha,
                    "target_git_sha": target_git,
                }
            )
            continue
        if target_git != base_git:
            conflicts.append(
                {
                    "path": path,
                    "op": op,
                    "reason": "the target branch changed this path since the snapshot"
                    if target_git and base_git
                    else ("the path exists in the target" if target_git else "the path was removed in the target"),
                    "base_git_sha": base_git,
                    "target_git_sha": target_git,
                }
            )
            continue
        files.append(
            {
                "path": path,
                "op": op,
                "status": "pending",
                "base_git_sha": base_git,
                "new_git_sha": new_git,
                "new_sha256": src_sha,
                "target_git_sha": target_git,
                "size_bytes": len(new_data) if new_data is not None else 0,
            }
        )
        a = (_text(base_data) or "").splitlines(keepends=True) if base_data is not None else []
        b = (_text(new_data) or "").splitlines(keepends=True) if new_data is not None else []
        diffs[path] = "".join(
            difflib.unified_diff(
                a,
                b,
                fromfile=f"a/{path}" if base_data is not None else "/dev/null",
                tofile=f"b/{path}" if new_data is not None else "/dev/null",
            )
        )[:MAX_DIFF]
    pending = [f for f in files if f["status"] == "pending"]
    if len(pending) > int(policy.get("max_files", 200)):
        problems.append({"code": "TOO_MANY_FILES", "path": "", "message": f"{len(pending)} files exceed the limit."})
    if total_bytes > int(policy.get("max_change_bytes", 5 * 1024 * 1024)):
        problems.append({"code": "CHANGE_TOO_LARGE", "path": "", "message": f"{total_bytes} bytes exceed the limit."})
    if not pending and not problems and not conflicts:
        problems.append(
            {"code": "NOTHING_TO_DELIVER", "path": "", "message": "The target already contains every change."}
        )
    doc = {
        "schema": SCHEMA_CHANGESET,
        **identity,
        "files": files,
        "conflicts": conflicts,
        "problems": problems,
        "summary": {
            "create": sum(1 for f in pending if f["op"] == "create"),
            "modify": sum(1 for f in pending if f["op"] == "modify"),
            "delete": sum(1 for f in pending if f["op"] == "delete"),
            "already_applied": sum(1 for f in files if f["status"] == "already_applied"),
            "conflicts": len(conflicts),
            "problems": len(problems),
            "bytes": total_bytes,
        },
    }
    doc["changeset_sha256"] = changeset_hash(doc)
    doc["diffs"] = diffs
    return doc


def changeset_hash(doc: dict[str, Any]) -> str:
    return sha256_hex(
        {
            "schema": SCHEMA_CHANGESET,
            **{
                k: doc.get(k)
                for k in (
                    "case_id",
                    "revision_sha256",
                    "repository",
                    "branch",
                    "branch_mode",
                    "target_head_sha",
                    "commit_message",
                )
            },
            "files": [
                {k: f.get(k) for k in ("path", "op", "status", "base_git_sha", "new_git_sha", "new_sha256")}
                for f in doc["files"]
            ],
        }
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
