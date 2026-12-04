"""
Patch application harness (Phase 8): a BuildSphere-owned program that runs
INSIDE the Assembly Sandbox against a copy of the repair workspace. In this
module it is only text.

It applies the approved structured patch with the same algorithm as
`patches.apply_hunks`, refusing paths that escape the workspace, symlinks,
hard links, non-regular files, stale base content and results whose hash
differs from the approved one. It writes each resulting file under
/workspace/out/repair/files/ and a report to /workspace/out/repair/report.json.
The control plane re-verifies every hash before creating the new revision.

The patch travels inside the program (compressed), so the sandbox job's spec
hash, and the proposal hash a person approved, cover the exact bytes applied.
"""

import base64
import hashlib
import json
import re
import zlib
from typing import Any

from src.quality.harness import CHUNK, LOADER

LABEL = "bsq/patch.apply@1"
OUT_DIR = "repair"

_PROGRAM = r"""
import base64, hashlib, json, os, stat, sys, zlib
PARAMS = json.loads(sys.argv[2])
OUT = "/workspace/out/repair"
os.makedirs(OUT + "/files", exist_ok=True)
PATCH = json.loads(zlib.decompress(base64.b64decode(PAYLOAD)))
ROOT = os.path.realpath(os.getcwd())

def sha(data):
    return hashlib.sha256(data).hexdigest()

def split(text):
    newline = "\r\n" if "\r\n" in text else "\n"
    trailing = text.endswith(newline)
    lines = text.split(newline) if text else []
    if trailing:
        lines.pop()
    return lines, newline, trailing

def join(lines, newline, trailing):
    if not lines:
        return ""
    return newline.join(lines) + (newline if trailing else "")

def apply_hunks(text, hunks):
    lines, newline, trailing = split(text)
    spans = sorted(((int(h["start_line"]), len(h["old_lines"]), h) for h in hunks), key=lambda x: x[0])
    previous_end = 0
    for start, length, _ in spans:
        if start < 1 or start > len(lines) + 1 or start <= previous_end:
            raise ValueError("hunk out of range or overlapping at line %d" % start)
        previous_end = start + max(length, 1) - 1
    for start, length, h in reversed(spans):
        if lines[start - 1:start - 1 + length] != list(h["old_lines"]):
            raise ValueError("stale base at line %d" % start)
        lines[start - 1:start - 1 + length] = list(h["new_lines"])
    if not lines:
        trailing = False
    elif not text:
        trailing = True
    return join(lines, newline, trailing)

def target(path):
    if path.startswith("/") or ".." in path.split("/") or "\\" in path or "\x00" in path:
        raise ValueError("unsafe path")
    current = ROOT
    for part in path.split("/"):
        current = os.path.join(current, part)
        if os.path.islink(current):
            raise ValueError("symlink in path")
    full = os.path.realpath(os.path.join(ROOT, path))
    if not full.startswith(ROOT + os.sep):
        raise ValueError("path escapes the workspace")
    return full

def read_regular(full):
    st = os.lstat(full)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("not a regular file")
    if st.st_nlink > 1:
        raise ValueError("hard link")
    with open(full, "rb") as fh:
        return fh.read()

results, ok = [], True
for f in PATCH["files"]:
    entry = {"path": f["path"], "op": f["op"]}
    try:
        full = target(f["path"])
        if f["op"] == "create":
            if os.path.lexists(full):
                raise ValueError("file already exists")
            data = f["content"].encode("utf-8")
        else:
            current = read_regular(full)
            if sha(current) != f["base_sha256"]:
                raise ValueError("stale base content")
            data = None if f["op"] == "delete" else apply_hunks(current.decode("utf-8"), f["hunks"]).encode("utf-8")
        if data is not None:
            if sha(data) != f["new_sha256"]:
                raise ValueError("result hash mismatch")
            dest = os.path.join(OUT, "files", f["path"])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as fh:
                fh.write(data)
        entry.update({"ok": True, "new_sha256": sha(data) if data is not None else None})
    except Exception as exc:
        ok = False
        entry.update({"ok": False, "error": (type(exc).__name__ + ": " + str(exc))[:300]})
    results.append(entry)
with open(OUT + "/report.json", "w", encoding="utf-8") as fh:
    json.dump({"status": "ran", "harness": sys.argv[1], "ok": ok, "files": results}, fh)
"""
_PAYLOAD_LINE = re.compile(r'^PAYLOAD = "([A-Za-z0-9+/=]+)"$', re.M)
TEMPLATE_SHA256 = hashlib.sha256(_PROGRAM.encode()).hexdigest()


def program(patch: dict[str, Any]) -> str:
    payload = base64.b64encode(zlib.compress(json.dumps(patch, sort_keys=True).encode(), 9)).decode()
    return f'PAYLOAD = "{payload}"\n' + _PROGRAM


def command(patch: dict[str, Any]) -> list[str]:
    encoded = base64.b64encode(zlib.compress(program(patch).encode(), 9)).decode()
    chunks = [encoded[i : i + CHUNK] for i in range(0, len(encoded), CHUNK)]
    if len(chunks) > 58:
        raise ValueError("the patch does not fit the sandbox argument limits")
    return ["python", "-I", "-c", LOADER, LABEL, json.dumps({"v": 1}), *chunks]


def patch_from_command(argv: list[str]) -> dict[str, Any] | None:
    """For the fake runtime: the patch embedded in a patch-harness command (no code is executed)."""
    if len(argv) < 7 or argv[:5] != ["python", "-I", "-c", LOADER, LABEL]:
        return None
    text = zlib.decompress(base64.b64decode("".join(argv[6:]))).decode()
    m = _PAYLOAD_LINE.search(text)
    if not m or text[m.end() + 1 :] != _PROGRAM:
        return None
    patch: dict[str, Any] = json.loads(zlib.decompress(base64.b64decode(m.group(1))))
    return patch


def command_sha256(patch: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(command(patch)).encode()).hexdigest()
