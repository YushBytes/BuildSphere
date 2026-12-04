"""
Verification planning (Phase 7): decides, deterministically from the frozen
input and the resolved profile, what each check will do:

- planned (static): analysis in the Boom task, no code executed;
- planned (execution): an exact sandbox request (curated image, harness
  command, limits, declared outputs) that becomes a sandbox job after approval;
- not_applicable / not_supported / incomplete / blocked, with a reason code.

The plan, and its hash, is what an owner/admin approves before any project
code runs. Nothing here executes anything.
"""

import posixpath
import re
import tomllib
from typing import Any

from src.config import get_settings
from src.intelligence.contracts import sha256_hex

from . import harness as harnesses
from .contracts import SCHEMA_PLAN
from .profiles import CHECKS, profile_checks

_ECOSYSTEM_MANIFESTS = {
    "package.json": "javascript",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "java",
    "go.mod": "go",
    "cargo.toml": "rust",
}
_PYTEST_HINT = re.compile(r"^\s*(import pytest|from pytest\b)|@pytest\.", re.M)


def detect(view: Any) -> dict[str, Any]:
    paths = [f.path for f in view.files]
    names = {posixpath.basename(p).lower(): p for p in paths}
    ecosystems: dict[str, dict[str, Any]] = {}
    py_files = [f.path for f in view.files if f.language == "python" and f.content_status == "stored"]
    if py_files:
        ecosystems["python"] = {"files": len(py_files)}
    for p in paths:
        base = posixpath.basename(p).lower()
        eco = _ECOSYSTEM_MANIFESTS.get(base) or ("dotnet" if base.endswith((".csproj", ".sln", ".fsproj")) else None)
        if eco:
            ecosystems.setdefault(eco, {"files": 0, "manifests": []})
            ecosystems[eco].setdefault("manifests", []).append(p)
    tests = [f.path for f in view.files if f.category == "test" and f.language == "python"]
    pyproject = view.texts.get("pyproject.toml", "")
    pytest_configured = (
        "pytest.ini" in names
        or "conftest.py" in names
        or "[tool.pytest" in pyproject
        or "[tool:pytest]" in view.texts.get("setup.cfg", "")
        or "[pytest]" in view.texts.get("tox.ini", "")
        or any(_PYTEST_HINT.search(view.texts.get(t, "")) for t in tests[:200])
    )
    mypy_targets = ["."]
    try:
        files_cfg = (tomllib.loads(pyproject).get("tool", {}).get("mypy", {}) or {}).get("files") if pyproject else None
    except tomllib.TOMLDecodeError:
        files_cfg = None
    if files_cfg or "mypy.ini" in names or ".mypy.ini" in names:
        mypy_targets = []  # the project's own configuration names the files
    return {
        "ecosystems": ecosystems,
        "python_test_files": len(tests),
        "test_framework": ("pytest" if pytest_configured else "unittest") if tests else None,
        "alembic_ini": "alembic.ini" in names,
        "mypy_targets": mypy_targets,
    }


def _image(kind: str) -> str | None:
    s = get_settings()
    preferred = s.quality_tool_image if kind == "tools" else s.quality_base_image
    if preferred in s.sandbox_images:
        return preferred
    return s.quality_base_image if s.quality_base_image in s.sandbox_images else None


def _execution(
    check_id: str,
    harness_id: str,
    image_kind: str,
    params: dict[str, Any],
    workspace: dict[str, str],
    limits: dict[str, int],
    purpose: str,
) -> dict[str, Any] | None:
    image = _image(image_kind)
    if image is None:
        return None
    h = harnesses.HARNESSES[harness_id]
    timeout = max(30, limits.get("wall_clock_seconds", 600) - 30)
    return {
        "key": check_id,
        "check_id": check_id,
        "harness": {"label": h.label, "sha256": h.sha256, "tool": h.tool},
        "request": {
            "workspace_id": workspace["id"],
            "workspace_revision": workspace["revision_sha256"],
            "image": image,
            "command": h.command({**params, "timeout": timeout}),
            "purpose": purpose,
            "outputs": [
                {
                    "path": harnesses.OUT_DIR,
                    "name": "quality-report",
                    "media_type": "application/json",
                    "max_bytes": 20 * 1024 * 1024,
                }
            ],
            "working_dir": None,
            "environment": {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "CI": "true"},
            "limits": dict(limits),
            "network": "none",
        },
    }


def plan(
    view: Any,
    resolved_profile: dict[str, Any],
    workspace: dict[str, str],
    sandbox_available: bool,
    migration_static: dict[str, Any] | None = None,
) -> dict[str, Any]:
    info = detect(view)
    ecosystems = info["ecosystems"]
    limits = {k: int(v) for k, v in resolved_profile["limits"].items()}
    checks: dict[str, dict[str, Any]] = {}
    executions: list[dict[str, Any]] = []
    others = sorted(e for e in ecosystems if e != "python")

    def entry(
        check_id: str,
        status: str,
        summary: str,
        reason: str | None = None,
        execution: dict[str, Any] | None = None,
        **extra: Any,
    ) -> None:
        checks[check_id] = {
            "check_id": check_id,
            "family": CHECKS[check_id].family,
            "status": status,
            "summary": summary,
            "reason_code": reason,
            "execution_key": execution["key"] if execution else None,
            **extra,
        }
        if execution:
            executions.append(execution)

    def execute(
        check_id: str, harness_id: str, image_kind: str, params: dict[str, Any], purpose: str, **extra: Any
    ) -> None:
        if not sandbox_available:
            entry(
                check_id,
                "blocked",
                "Sandbox execution is not available on this server; the check cannot run.",
                "SANDBOX_UNAVAILABLE",
                **extra,
            )
            return
        ex = _execution(check_id, harness_id, image_kind, params, workspace, limits, purpose)
        if ex is None:
            entry(
                check_id,
                "not_supported",
                "No curated execution image is configured for this check.",
                "IMAGE_NOT_CONFIGURED",
                **extra,
            )
            return
        entry(
            check_id,
            "planned",
            f"Runs {harnesses.HARNESSES[harness_id].label} in the sandbox.",
            None,
            ex,
            unverified_ecosystems=others,
            **extra,
        )

    for check_id in profile_checks(resolved_profile):
        if not CHECKS[check_id].executes_code:
            entry(check_id, "planned", "Static analysis of the frozen input (no code is executed).")
            continue
        if check_id == "migrations_runtime":
            if not (migration_static or {}).get("details", {}).get("frameworks"):
                entry(check_id, "not_applicable", "No migrations were found.")
            elif not (info["alembic_ini"] and (migration_static or {}).get("details", {}).get("runtime_supported")):
                entry(
                    check_id,
                    "not_supported",
                    "Runtime migration checks support Alembic projects with alembic.ini only.",
                    "FRAMEWORK_NOT_SUPPORTED",
                )
            else:
                execute(check_id, "migrations.alembic", "tools", {}, "test")
            continue
        if "python" not in ecosystems:
            if others:
                entry(
                    check_id,
                    "not_supported",
                    f"No {check_id} support for: {', '.join(others)} (no curated "
                    "toolchain image; dependency installation is unavailable without network).",
                    "ECOSYSTEM_NOT_SUPPORTED",
                    unverified_ecosystems=others,
                )
            else:
                entry(check_id, "not_applicable", "No source code that this check applies to.")
            continue
        if check_id == "build":
            execute(check_id, "build.python", "base", {}, "build")
        elif check_id == "tests":
            if info["test_framework"] is None:
                entry(
                    check_id,
                    "incomplete",
                    "No Python test files were found: there is no test evidence.",
                    "NO_TESTS_FOUND",
                )
            elif info["test_framework"] == "pytest":
                execute(check_id, "tests.pytest", "tools", {}, "test", framework="pytest")
            else:
                execute(check_id, "tests.unittest", "base", {"start": "."}, "test", framework="unittest")
        elif check_id == "lint":
            execute(check_id, "lint.ruff", "tools", {"mode": "lint"}, "lint")
        elif check_id == "format":
            execute(check_id, "format.ruff", "tools", {"mode": "format"}, "lint")
        elif check_id == "typecheck":
            execute(check_id, "typecheck.mypy", "tools", {"targets": info["mypy_targets"]}, "typecheck")
    doc = {
        "schema": SCHEMA_PLAN,
        "detected": info,
        "checks": checks,
        "executions": executions,
        "harnesses": {e["harness"]["label"]: e["harness"] for e in executions},
    }
    doc["plan_sha256"] = plan_hash(doc)
    return doc


def plan_hash(doc: dict[str, Any]) -> str:
    """Binds the approval to every exact sandbox request in the plan (image, argv incl. harness bytes, limits)."""
    return sha256_hex({"schema": SCHEMA_PLAN, "executions": [e["request"] for e in doc["executions"]]})
