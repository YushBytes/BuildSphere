"""
Quality harnesses (Phase 7): small, versioned, BuildSphere-owned Python
programs that run INSIDE the Assembly Sandbox and write a structured report
to /workspace/out/quality/report.json. They are never executed by the API or
the Boom worker: in this module they are only text.

A harness travels in the sandbox command as compressed base64 chunks behind a
fixed loader (job arguments are limited to 1000 characters each):

    python -I -c <LOADER> <label> <params-json> <chunk> <chunk> ...

The full command, and therefore the harness bytes, is part of the sandbox job
spec, so the person approving a quality plan approves these exact programs
(plan views show each harness's label, sha256 and source). The harnesses use
only the standard library and the tools present in the curated image; if a
tool is missing they report `tool_unavailable` (-> NOT_SUPPORTED), never a pass.
"""

import base64
import hashlib
import json
import zlib
from dataclasses import dataclass

LOADER = (
    "import sys,zlib,base64;exec(compile(zlib.decompress(base64.b64decode(''.join(sys.argv[3:]))),sys.argv[1],'exec'))"
)
CHUNK = 900
OUT_DIR = "quality"  # under /workspace/out
REPORT = f"{OUT_DIR}/report.json"

_PRELUDE = r"""
import importlib.util, json, os, shutil, subprocess, sys, time
sys.dont_write_bytecode = True
LABEL = sys.argv[1]
PARAMS = json.loads(sys.argv[2])
OUT = "/workspace/out/quality"
os.makedirs(OUT, exist_ok=True)
CAP = 64 * 1024

def emit(doc):
    doc["harness"] = LABEL
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)

def tail(data):
    if isinstance(data, bytes):
        data = data.decode("utf-8", "replace")
    return data[-CAP:]

def have(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False

def run(argv, timeout):
    started = time.monotonic()
    try:
        p = subprocess.run(argv, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        return None, exc.stdout or b"", exc.stderr or b"", int((time.monotonic() - started) * 1000)
    return p.returncode, p.stdout, p.stderr, int((time.monotonic() - started) * 1000)

def present(*names):
    return [n for n in names if os.path.exists(n)]
"""

_BUILD_PYTHON = r"""
SKIP = {".git", "node_modules", "__pycache__", ".tox", ".venv", "venv", "env", "build", "dist", ".mypy_cache"}
errors, count = [], 0
started = time.monotonic()
for root, dirs, files in os.walk("."):
    dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
    for name in sorted(files):
        if not name.endswith(".py"):
            continue
        path = os.path.join(root, name)[2:]
        count += 1
        try:
            with open(path, "rb") as fh:
                compile(fh.read(), path, "exec", dont_inherit=True)  # compiles; never executes
        except SyntaxError as exc:
            errors.append({"path": path, "line": exc.lineno, "message": str(exc.msg)[:300]})
        except (ValueError, UnicodeDecodeError) as exc:
            errors.append({"path": path, "line": None, "message": type(exc).__name__})
emit({"status": "ran", "tool": {"name": "python-compile", "version": sys.version.split()[0]},
      "verdict": "failed" if errors else "passed", "files": count, "errors": errors[:500],
      "duration_ms": int((time.monotonic() - started) * 1000)})
"""

_TESTS_PYTEST = r"""
if not have("pytest"):
    emit({"status": "tool_unavailable", "tool": {"name": "pytest"}})
    raise SystemExit(0)
version = run([sys.executable, "-m", "pytest", "--version"], 60)
argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=" + OUT + "/junit.xml",
        "-o", "junit_family=xunit2"]
code, out, err, ms = run(argv, PARAMS["timeout"])
emit({"status": "timeout" if code is None else "ran",
      "tool": {"name": "pytest", "version": tail(version[1] or version[2]).strip()[:100]},
      "exit_code": code, "duration_ms": ms, "junit": "junit.xml" if os.path.exists(OUT + "/junit.xml") else None,
      "output_tail": tail(out), "stderr_tail": tail(err),
      "config": present("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "conftest.py")})
"""

_TESTS_UNITTEST = r"""
import io, signal, traceback, unittest
sys.path.insert(0, os.getcwd())
cases, started = [], time.monotonic()

class Result(unittest.TestResult):
    def startTest(self, test):
        self._t = time.monotonic()
        super().startTest(test)
    def _rec(self, test, outcome, err=None):
        msg = self._exc_info_to_string(err, test) if isinstance(err, tuple) else (err or "")
        cases.append({"id": test.id(), "outcome": outcome, "message": msg[-4000:],
                      "duration_ms": int((time.monotonic() - getattr(self, "_t", time.monotonic())) * 1000)})
    def addSuccess(self, test):
        super().addSuccess(test); self._rec(test, "passed")
    def addFailure(self, test, err):
        super().addFailure(test, err); self._rec(test, "failed", err)
    def addError(self, test, err):
        super().addError(test, err); self._rec(test, "error", err)
    def addSkip(self, test, reason):
        super().addSkip(test, reason); self._rec(test, "skipped", str(reason))
    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err); self._rec(test, "skipped", "expected failure")
    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test); self._rec(test, "failed", "unexpected success")

def on_timeout(signum, frame):
    raise TimeoutError()

signal.signal(signal.SIGALRM, on_timeout)
signal.alarm(int(PARAMS["timeout"]))
captured = io.StringIO()
status = "ran"
loader_errors = []
try:
    real_out, real_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = captured
    try:
        loader = unittest.TestLoader()
        suite = loader.discover(PARAMS.get("start", "."), pattern=PARAMS.get("pattern", "test*.py"), top_level_dir=".")
        loader_errors = [str(e)[-4000:] for e in getattr(loader, "errors", [])]
        suite.run(Result())
    finally:
        sys.stdout, sys.stderr = real_out, real_err
except TimeoutError:
    status = "timeout"
signal.alarm(0)
emit({"status": status, "tool": {"name": "unittest", "version": sys.version.split()[0]}, "cases": cases[:5000],
      "loader_errors": loader_errors[:200], "duration_ms": int((time.monotonic() - started) * 1000),
      "output_tail": tail(captured.getvalue())})
"""

_RUFF = r"""
exe = shutil.which("ruff")
cmd = [exe] if exe else ([sys.executable, "-m", "ruff"] if have("ruff") else None)
if cmd is None:
    emit({"status": "tool_unavailable", "tool": {"name": "ruff"}})
    raise SystemExit(0)
version = run(cmd + ["--version"], 60)
config = present("ruff.toml", ".ruff.toml", "pyproject.toml")
if PARAMS["mode"] == "lint":
    code, out, err, ms = run(cmd + ["check", "--output-format", "json", "--no-cache", "--force-exclude", "."],
                             PARAMS["timeout"])
    try:
        report = json.loads(out or b"[]")
    except ValueError:
        report = None
    emit({"status": "timeout" if code is None else "ran", "tool": {"name": "ruff", "version": tail(version[1]).strip()},
          "mode": "lint", "exit_code": code, "duration_ms": ms, "report": report, "cwd": os.getcwd(),
          "stderr_tail": tail(err), "config": config})
else:
    code, out, err, ms = run(cmd + ["format", "--check", "--no-cache", "--force-exclude", "."], PARAMS["timeout"])
    emit({"status": "timeout" if code is None else "ran", "tool": {"name": "ruff", "version": tail(version[1]).strip()},
          "mode": "format", "exit_code": code, "duration_ms": ms, "output_tail": tail(out), "stderr_tail": tail(err),
          "config": config})
"""

_MYPY = r"""
if not have("mypy"):
    emit({"status": "tool_unavailable", "tool": {"name": "mypy"}})
    raise SystemExit(0)
version = run([sys.executable, "-m", "mypy", "--version"], 60)
config = present("mypy.ini", ".mypy.ini", "pyproject.toml", "setup.cfg")
argv = [sys.executable, "-m", "mypy", "--no-error-summary", "--show-error-codes", "--show-column-numbers",
        "--no-pretty", "--hide-error-context", "--cache-dir", "/dev/null"] + PARAMS.get("targets", ["."])
code, out, err, ms = run(argv, PARAMS["timeout"])
emit({"status": "timeout" if code is None else "ran", "tool": {"name": "mypy", "version": tail(version[1]).strip()},
      "exit_code": code, "duration_ms": ms, "output_tail": tail(out), "stderr_tail": tail(err), "config": config})
"""

_ALEMBIC = r"""
import sqlite3, traceback
if not have("alembic") or not os.path.exists("alembic.ini"):
    emit({"status": "tool_unavailable", "tool": {"name": "alembic"}})
    raise SystemExit(0)
sys.path.insert(0, os.getcwd())
url = "sqlite:////tmp/bsq-disposable-migrations.db"  # disposable database created for this run, in the sandbox
for var in ("DATABASE_URL", "SQLALCHEMY_DATABASE_URI", "SQLALCHEMY_DATABASE_URL", "DB_URL", "ALEMBIC_DATABASE_URL"):
    os.environ[var] = url  # only this harness process; nothing from the host is inherited
from alembic import command
from alembic.config import Config
import alembic
steps = []
def step(name, fn):
    started = time.monotonic()
    try:
        fn()
        steps.append({"step": name, "ok": True, "duration_ms": int((time.monotonic() - started) * 1000)})
        return True
    except BaseException as exc:
        steps.append({"step": name, "ok": False, "error": (type(exc).__name__ + ": " + str(exc))[:2000],
                      "trace_tail": traceback.format_exc()[-3000:]})
        return False
cfg = Config("alembic.ini")
cfg.set_main_option("sqlalchemy.url", url)
ok = step("upgrade_head", lambda: command.upgrade(cfg, "head"))
ok = ok and step("downgrade_base", lambda: command.downgrade(cfg, "base"))
ok = ok and step("upgrade_head_again", lambda: command.upgrade(cfg, "head"))
drift = {"status": "not_checked"}
if ok and hasattr(command, "check"):
    try:
        command.check(cfg)
        drift = {"status": "no_drift"}
    except BaseException as exc:
        # Only alembic's "diffs detected" means drift; anything else means the check could not run.
        found = type(exc).__name__ == "AutogenerateDiffsDetected"
        drift = {"status": "drift" if found else "check_error", "detail": (type(exc).__name__ + ": " + str(exc))[:2000]}
emit({"status": "ran", "tool": {"name": "alembic", "version": alembic.__version__},
      "database": {"engine": "sqlite", "version": sqlite3.sqlite_version, "disposable": True}, "steps": steps,
      "verdict": "passed" if ok else "failed", "drift": drift})
"""


@dataclass(frozen=True)
class Harness:
    harness_id: str
    version: int
    source: str
    tool: str

    @property
    def label(self) -> str:
        return f"bsq/{self.harness_id}@{self.version}"

    @property
    def program(self) -> str:
        return _PRELUDE + self.source

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.program.encode()).hexdigest()

    def command(self, params: dict[str, object]) -> list[str]:
        encoded = base64.b64encode(zlib.compress(self.program.encode(), 9)).decode()
        chunks = [encoded[i : i + CHUNK] for i in range(0, len(encoded), CHUNK)]
        raw = json.dumps(params, sort_keys=True, separators=(",", ":"))
        if len(raw) > 1000 or len(chunks) > 58:
            raise ValueError(f"harness {self.label} does not fit the sandbox argument limits")
        return ["python", "-I", "-c", LOADER, self.label, raw, *chunks]

    def view(self) -> dict[str, object]:
        return {"label": self.label, "tool": self.tool, "sha256": self.sha256, "source": self.program}


HARNESSES: dict[str, Harness] = {
    h.harness_id: h
    for h in (
        Harness("build.python", 1, _BUILD_PYTHON, "python-compile"),
        Harness("tests.pytest", 1, _TESTS_PYTEST, "pytest"),
        Harness("tests.unittest", 1, _TESTS_UNITTEST, "unittest"),
        Harness("lint.ruff", 1, _RUFF, "ruff"),
        Harness("format.ruff", 1, _RUFF, "ruff"),
        Harness("typecheck.mypy", 1, _MYPY, "mypy"),
        Harness("migrations.alembic", 1, _ALEMBIC, "alembic"),
    )
}


def parse_label(argv: list[str]) -> tuple[str, dict[str, object]] | None:
    """For the fake runtime and diagnostics: (label, params) of a harness command, else None."""
    if len(argv) >= 6 and argv[:4] == ["python", "-I", "-c", LOADER] and argv[4].startswith("bsq/"):
        return argv[4], json.loads(argv[5])
    return None
