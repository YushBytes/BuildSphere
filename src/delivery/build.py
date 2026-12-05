"""
Release build harness (Phase 9): a BuildSphere-owned program that runs INSIDE
the Assembly Sandbox (network none, gVisor in production) on a workspace at the
exact verified revision. In this module it is only text.

Supported ecosystem: Python only. The build
- refuses symlinks, hard links and non-regular files (nothing outside the workspace is read);
- byte-compiles every .py file in memory (syntax check; no bytecode is written);
- produces a deterministic source archive `build/source.tar.gz` (sorted members,
  mtime 0, uid/gid 0, normalized modes, gzip mtime 0) and `build/manifest.json`
  (path, sha256, size of every archived file) plus `build/report.json`.

Wheels are NOT built: the curated images have no offline build backend
(setuptools/hatchling) and the sandbox has no network, so a wheel build would need
a pinned build-tool image that does not exist yet. This is reported, not hidden.

The control plane re-verifies the archive's hash, re-reads every member and checks
it against the verified revision manifest before the artifact is accepted.
"""

import base64
import gzip
import hashlib
import io
import json
import tarfile
import zlib
from typing import Any

from src.quality.harness import CHUNK, LOADER

LABEL = "bsq/delivery.build@1"
OUT_DIR = "build"
ARCHIVE = f"{OUT_DIR}/source.tar.gz"
ECOSYSTEM = "python"
ARTIFACT_KIND = "python-source-archive"

_ARCHIVE_CODE = r'''
def make_archive(files):
    """files: sorted list of (path, bytes, executable). Deterministic tar.gz bytes."""
    import gzip as _gz, io as _io, tarfile as _tf
    raw = _io.BytesIO()
    with _tf.open(fileobj=raw, mode="w", format=_tf.USTAR_FORMAT) as tar:
        for path, data, executable in files:
            info = _tf.TarInfo(path)
            info.size, info.mtime, info.uid, info.gid = len(data), 0, 0, 0
            info.uname = info.gname = ""
            info.mode = 0o755 if executable else 0o644
            tar.addfile(info, _io.BytesIO(data))
    out = _io.BytesIO()
    with _gz.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as gz:
        gz.write(raw.getvalue())
    return out.getvalue()
'''

_PROGRAM = (
    _ARCHIVE_CODE
    + r"""
import hashlib, json, os, stat, sys
OUT = "/workspace/out/build"
os.makedirs(OUT, exist_ok=True)
ROOT = os.path.realpath(os.getcwd())
files, errors, refused = [], [], []
for dirpath, dirnames, filenames in os.walk(ROOT, followlinks=False):
    dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__"))
    for d in list(dirnames):
        if os.path.islink(os.path.join(dirpath, d)):
            refused.append(os.path.relpath(os.path.join(dirpath, d), ROOT) + ": symlinked directory")
            dirnames.remove(d)
    for name in sorted(filenames):
        full = os.path.join(dirpath, name)
        rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
        st = os.lstat(full)
        if not stat.S_ISREG(st.st_mode):
            refused.append(rel + ": not a regular file")
            continue
        if st.st_nlink > 1:
            refused.append(rel + ": hard link")
            continue
        with open(full, "rb") as fh:
            data = fh.read()
        if rel.endswith(".py"):
            try:
                compile(data, rel, "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as exc:
                errors.append({"path": rel, "line": getattr(exc, "lineno", None), "error": str(exc)[:200]})
        files.append((rel, data, bool(st.st_mode & 0o111)))
files.sort()
archive = make_archive(files)
with open(OUT + "/source.tar.gz", "wb") as fh:
    fh.write(archive)
manifest = [[p, hashlib.sha256(d).hexdigest(), len(d)] for p, d, _ in files]
with open(OUT + "/manifest.json", "w", encoding="utf-8") as fh:
    json.dump({"files": manifest}, fh)
ok = not errors and not refused
with open(OUT + "/report.json", "w", encoding="utf-8") as fh:
    json.dump({"status": "ran", "harness": sys.argv[1], "ok": ok, "ecosystem": "python",
               "artifact": {"path": "build/source.tar.gz", "sha256": hashlib.sha256(archive).hexdigest(),
                            "size_bytes": len(archive), "kind": "python-source-archive"},
               "files": len(files), "compile_errors": errors[:50], "refused": refused[:50],
               "python": sys.version.split()[0]}, fh)
"""
)
TEMPLATE_SHA256 = hashlib.sha256(_PROGRAM.encode()).hexdigest()


def command() -> list[str]:
    encoded = base64.b64encode(zlib.compress(_PROGRAM.encode(), 9)).decode()
    chunks = [encoded[i : i + CHUNK] for i in range(0, len(encoded), CHUNK)]
    return ["python", "-I", "-c", LOADER, LABEL, json.dumps({"v": 1}), *chunks]


def command_sha256() -> str:
    return hashlib.sha256(json.dumps(command()).encode()).hexdigest()


def is_build_command(argv: list[str]) -> bool:
    return argv == command()


def make_archive(files: list[tuple[str, bytes, bool]]) -> bytes:
    """The same archive algorithm the in-sandbox program uses (our own code, executed from this module's text)."""
    ns: dict[str, Any] = {}
    exec(compile(_ARCHIVE_CODE, "delivery-build-archive", "exec"), ns)  # noqa: S102 — BuildSphere's own code
    data: bytes = ns["make_archive"](files)
    return data


def read_archive(data: bytes, max_members: int = 20_000) -> dict[str, bytes]:
    """Re-reads an archive for verification; refuses anything but regular files with safe names."""
    out: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(gzip.decompress(data)), mode="r:") as tar:
            for i, m in enumerate(tar):
                if i >= max_members:
                    raise ValueError("too many members")
                if not m.isreg() or m.name.startswith("/") or ".." in m.name.split("/") or m.name in out:
                    raise ValueError(f"unsafe member {m.name!r}")
                fh = tar.extractfile(m)
                assert fh is not None
                out[m.name] = fh.read()
    except (OSError, tarfile.TarError, EOFError) as exc:
        raise ValueError(f"invalid archive: {type(exc).__name__}") from None
    return out


def plan(build_limits: dict[str, int], image: str, image_ref: str | None) -> dict[str, Any]:
    return {
        "harness": LABEL,
        "harness_template_sha256": TEMPLATE_SHA256,
        "command_sha256": command_sha256(),
        "ecosystem": ECOSYSTEM,
        "artifact_kind": ARTIFACT_KIND,
        "image": image,
        "image_ref": image_ref,
        "network": "none",
        "limits": {
            "wall_clock_seconds": int(build_limits.get("wall_clock_seconds", 600)),
            "memory_mib": int(build_limits.get("memory_mib", 1024)),
            "max_processes": 64,
            "cpu_millicores": 1000,
        },
        "outputs": [
            {"path": OUT_DIR, "name": "build", "media_type": "application/octet-stream", "max_bytes": 48 * 1024 * 1024}
        ],
        "not_supported": ["wheel builds (no offline build backend in the curated images)", "non-Python ecosystems"],
    }


def fake_build_emulator(argv: list[str], inputs: dict[str, bytes]) -> Any:
    """
    Development/test runtime only (SANDBOX_BACKEND=fake, refused in production): emulates BuildSphere's OWN build
    harness with the identical archive algorithm. Never project code. Reports a compile error when a .py input
    does not parse (checked with compile() on the control plane's interpreter: no project code is executed).
    """
    if not is_build_command(argv):
        return None
    files = sorted((p, d, False) for p, d in inputs.items())
    errors = []
    for p, d, _ in files:
        if p.endswith(".py"):
            try:
                compile(d, p, "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as exc:
                errors.append({"path": p, "line": getattr(exc, "lineno", None), "error": str(exc)[:200]})
    archive = make_archive(files)
    report = {
        "status": "ran",
        "harness": LABEL,
        "ok": not errors,
        "ecosystem": ECOSYSTEM,
        "artifact": {
            "path": ARCHIVE,
            "sha256": hashlib.sha256(archive).hexdigest(),
            "size_bytes": len(archive),
            "kind": ARTIFACT_KIND,
        },
        "files": len(files),
        "compile_errors": errors,
        "refused": [],
        "python": "fake-runtime",
    }
    manifest = {"files": [[p, hashlib.sha256(d).hexdigest(), len(d)] for p, d, _ in files]}
    return (
        b"build ran\n",
        b"",
        0,
        {
            ARCHIVE: archive,
            f"{OUT_DIR}/manifest.json": json.dumps(manifest).encode(),
            f"{OUT_DIR}/report.json": json.dumps(report).encode(),
        },
    )
