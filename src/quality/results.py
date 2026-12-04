"""
Turning sandbox evidence into check results (Phase 7).

Rules, in order:
1. The sandbox job's own outcome first: a timeout is `timed_out`, a runtime
   that could not provide isolation is `blocked`, a memory kill or rejected
   output is `error` (environment), a cancellation is `cancelled`.
2. Then the harness report must exist and parse; otherwise `error`
   (REPORT_MISSING / REPORT_UNPARSEABLE). A missing tool is `not_supported`.
3. A pass is claimed only when the structured report proves it, and is
   consistent with the tool's exit status. Anything inconsistent is `error`.
Text taken from logs into findings or reports is redacted and bounded.
"""

import json
import re
import xml.etree.ElementTree as ET
from typing import Any

from .contracts import check_result, finding
from .secrets import redact

_BLOCKED = (
    "RUNTIME_PROFILE_UNAVAILABLE",
    "RUNTIME_UNAVAILABLE",
    "SANDBOX_DISABLED",
    "SPEC_TAMPERED",
    "APPROVAL_MISMATCH",
    "WORKSPACE_CHANGED",
    "WORKSPACE_INTEGRITY_FAILED",
    "SNAPSHOT_INTEGRITY_FAILED",
    "WORKSPACE_EXPIRED",
    "WORKSPACE_NOT_ACTIVE",
    "REJECTED",
)
_MYPY = re.compile(
    r"^(?P<path>[^:\n]+):(?P<line>\d+):(?:(?P<col>\d+):)? (?P<sev>error|warning|note): (?P<msg>.*?)"
    r"(?:\s+\[(?P<code>[a-z0-9-]+)\])?$"
)
_MISSING_MODULE = re.compile(r"No module named '([A-Za-z0-9_.]+)'")
MAX_CASES = 2000


def _text(value: Any, limit: int = 2000) -> str:
    return redact(str(value or ""))[:limit]


def job_outcome(job: dict[str, Any]) -> dict[str, Any] | None:
    """A check result decided by the sandbox job alone, or None when the harness report decides."""
    status, code = job.get("status"), job.get("failure_code")
    if status == "cancelled":
        return check_result("cancelled", summary="The sandbox job was cancelled.", reason_code=code or "CANCELLED")
    if status == "expired" or code == "DEADLINE_EXCEEDED":
        return check_result(
            "timed_out", summary="The check exceeded its sandbox deadline; no verdict.", reason_code="DEADLINE_EXCEEDED"
        )
    if code in _BLOCKED:
        return check_result("blocked", summary=f"Execution was prevented: {code}.", reason_code=code)
    if code == "MEMORY_LIMIT_EXCEEDED":
        return check_result(
            "error", summary="The check was killed at the sandbox memory limit (environment).", reason_code=code
        )
    if code and code.startswith("UNSAFE_OUTPUT"):
        return check_result("error", summary="The sandbox output was rejected as unsafe.", reason_code=code)
    if status not in ("completed", "failed"):
        return check_result("error", summary=f"The sandbox job ended in state {status}.", reason_code=code or status)
    if status == "failed" and code not in ("COMMAND_FAILED", None):
        return check_result("error", summary=f"The sandbox job failed: {code}.", reason_code=code)
    return None


def load_report(files: dict[str, bytes]) -> dict[str, Any] | None:
    raw = files.get("quality/report.json")
    if raw is None:
        return None
    try:
        doc = json.loads(raw)
    except ValueError:
        return {"status": "__unparseable__"}
    return doc if isinstance(doc, dict) else {"status": "__unparseable__"}


def _common(report: dict[str, Any] | None) -> dict[str, Any] | None:
    if report is None:
        return check_result(
            "error", summary="The harness produced no report; nothing was verified.", reason_code="REPORT_MISSING"
        )
    if report.get("status") == "__unparseable__":
        return check_result(
            "error", summary="The harness report could not be parsed.", reason_code="REPORT_UNPARSEABLE"
        )
    if report.get("status") == "tool_unavailable":
        tool = (report.get("tool") or {}).get("name", "tool")
        return check_result(
            "not_supported",
            summary=f"{tool} is not available in the curated image.",
            reason_code="TOOL_UNAVAILABLE",
            tool=report.get("tool"),
        )
    if report.get("status") == "timeout":
        return check_result(
            "timed_out",
            summary="The tool exceeded the harness timeout; no verdict.",
            reason_code="TOOL_TIMEOUT",
            tool=report.get("tool"),
        )
    if report.get("status") != "ran":
        return check_result("error", summary="Unexpected harness status.", reason_code="REPORT_INVALID")
    return None


# ── build ────────────────────────────────────────────────────────────────────


def build(job: dict[str, Any], files: dict[str, bytes], plan_entry: dict[str, Any]) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    errors = report.get("errors") or []
    findings = [
        finding(
            check_id="build",
            rule="build.syntax_error",
            category="build",
            severity="high",
            confidence="high",
            kind="tool_result",
            title="Python file does not compile",
            description=_text(e.get("message")),
            path=e.get("path"),
            line_start=e.get("line"),
            recommendation="Fix the syntax error.",
            evidence={"tool": "python-compile"},
        )
        for e in errors[:500]
    ]
    verdict = report.get("verdict")
    if verdict not in ("passed", "failed") or (verdict == "passed") != (not errors):
        return check_result("error", summary="Inconsistent build report.", reason_code="REPORT_INCONSISTENT")
    unverified = plan_entry.get("unverified_ecosystems") or []
    metrics = {
        "files_compiled": report.get("files", 0),
        "errors": len(errors),
        "duration_ms": report.get("duration_ms"),
    }
    if verdict == "failed":
        return check_result(
            "failed",
            summary=f"{len(errors)} Python file(s) failed to compile.",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
        )
    if unverified:
        return check_result(
            "incomplete",
            summary="Python sources compile; builds for " + ", ".join(unverified) + " were not verified.",
            reason_code="PARTIAL_COVERAGE",
            metrics=metrics,
            tool=report.get("tool"),
            details={"unverified_ecosystems": unverified},
        )
    return check_result(
        "passed",
        summary=f"All {report.get('files', 0)} Python files compile (byte-compilation in "
        "the sandbox; packaging builds that need registry access are not run).",
        metrics=metrics,
        tool=report.get("tool"),
    )


# ── tests ────────────────────────────────────────────────────────────────────


def _safe_xml(raw: bytes) -> ET.Element:
    head = raw[:4096].decode("utf-8", "replace")
    if re.search(r"<!DOCTYPE|<!ENTITY", head + raw.decode("utf-8", "replace"), re.I):
        raise ValueError("DTD/entities are not accepted")
    return ET.fromstring(raw)


def parse_junit(raw: bytes) -> dict[str, Any]:
    """JUnit XML (pytest, JUnit, Jest/Vitest/.NET reporters). Raises ValueError when it is not trustworthy."""
    root = _safe_xml(raw)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("not a JUnit document")
    cases = []
    for suite in suites:
        for tc in suite.findall("testcase"):
            outcome, message = "passed", ""
            for child in tc:
                if child.tag in ("failure", "error"):
                    outcome = "failed" if child.tag == "failure" else "error"
                    message = (child.get("message") or "") + "\n" + (child.text or "")
                    break
                if child.tag == "skipped":
                    outcome, message = "skipped", child.get("message") or ""
            name, classname = tc.get("name") or "", tc.get("classname") or ""
            collection = outcome == "error" and (not classname or "collection failure" in message.lower())
            try:
                seconds = float(tc.get("time") or 0)
            except ValueError:
                seconds = 0.0
            cases.append(
                {
                    "id": f"{classname}::{name}" if classname else name,
                    "outcome": outcome,
                    "collection_error": collection,
                    "message": message,
                    "file": tc.get("file"),
                    "line": int(line_attr) if (line_attr := tc.get("line") or "").isdigit() else None,
                    "duration_ms": int(seconds * 1000),
                }
            )
    return {"cases": cases}


def _from_unittest(report: dict[str, Any]) -> dict[str, Any]:
    cases = []
    for c in report.get("cases") or []:
        cid = str(c.get("id", ""))
        collection = cid.startswith(("unittest.loader._FailedTest", "unittest.loader.ModuleImportFailure"))
        cases.append(
            {
                "id": cid,
                "outcome": c.get("outcome"),
                "collection_error": collection,
                "message": c.get("message") or "",
                "file": None,
                "line": None,
                "duration_ms": c.get("duration_ms"),
            }
        )
    for err in report.get("loader_errors") or []:
        cases.append(
            {
                "id": "loader",
                "outcome": "error",
                "collection_error": True,
                "message": err,
                "file": None,
                "line": None,
                "duration_ms": 0,
            }
        )
    return {"cases": cases}


def tests(
    job: dict[str, Any], files: dict[str, bytes], plan_entry: dict[str, Any], third_party: set[str]
) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    framework = plan_entry.get("framework")
    exit_code = report.get("exit_code")
    try:
        if framework == "pytest":
            if not report.get("junit") or "quality/junit.xml" not in files:
                if exit_code == 5:
                    return check_result(
                        "incomplete",
                        summary="pytest collected no tests: no test evidence.",
                        reason_code="NO_TESTS_COLLECTED",
                        tool=report.get("tool"),
                    )
                return check_result(
                    "error",
                    summary=f"pytest ended with exit status {exit_code} and no JUnit report.",
                    reason_code="REPORT_MISSING",
                    tool=report.get("tool"),
                    details={"output_tail": _text(report.get("output_tail"), 4000)},
                )
            parsed = parse_junit(files["quality/junit.xml"])
        else:
            parsed = _from_unittest(report)
    except (ValueError, ET.ParseError):
        return check_result(
            "error",
            summary="The test report could not be parsed reliably; no result is claimed.",
            reason_code="REPORT_UNPARSEABLE",
            tool=report.get("tool"),
        )
    cases = parsed["cases"]
    counts = {
        k: sum(1 for c in cases if c["outcome"] == k and not c["collection_error"])
        for k in ("passed", "failed", "error", "skipped")
    }
    collection = [c for c in cases if c["collection_error"]]
    missing = sorted(
        {
            m.group(1).split(".")[0]
            for c in collection + [c for c in cases if c["outcome"] == "error"]
            for m in [_MISSING_MODULE.search(c["message"])]
            if m
        }
    )
    env_missing = [m for m in missing if m.lower().replace("_", "-") in third_party]
    total = counts["passed"] + counts["failed"] + counts["error"] + counts["skipped"]
    metrics = {
        **counts,
        "total": total,
        "collection_errors": len(collection),
        "duration_ms": report.get("duration_ms"),
        "framework": framework,
    }
    findings = []
    for c in [c for c in cases if c["outcome"] in ("failed", "error")][:500]:
        kind = "collection error" if c["collection_error"] else ("failure" if c["outcome"] == "failed" else "error")
        findings.append(
            finding(
                check_id="tests",
                rule=f"tests.{kind.replace(' ', '_')}",
                category="tests",
                severity="high",
                confidence="high",
                kind="tool_result",
                title=f"Test {kind}: {c['id'][:200]}",
                description=_text(c["message"], 2000),
                path=c.get("file"),
                line_start=c.get("line"),
                recommendation="Investigate the failing test; Quality Guardian never changes tests.",
                evidence={"test_id": c["id"][:300], "framework": framework},
                extra=c["id"][:200],
            )
        )
    details = {
        "cases": [{**c, "message": _text(c["message"], 1500)} for c in cases[:MAX_CASES]],
        "cases_truncated": len(cases) > MAX_CASES,
        "exit_code": exit_code,
        "missing_modules": missing,
    }
    if env_missing and (collection or counts["error"]) and not counts["failed"]:
        return check_result(
            "error",
            summary="Tests could not run: declared dependencies are not installed in the "
            f"sandbox ({', '.join(env_missing[:5])}). Dependency installation needs network access, "
            "which is denied.",
            reason_code="DEPENDENCIES_UNAVAILABLE",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
            details=details,
        )
    if counts["failed"] or counts["error"] or collection:
        return check_result(
            "failed",
            summary=f"{counts['failed']} failed, {counts['error']} errors, "
            f"{len(collection)} collection errors out of {total} tests.",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
            details=details,
        )
    if counts["passed"] == 0:
        return check_result(
            "incomplete",
            summary="No test passed or failed (all skipped or none ran): no test evidence.",
            reason_code="NO_TESTS_EXECUTED",
            metrics=metrics,
            tool=report.get("tool"),
            details=details,
        )
    if framework == "pytest" and exit_code != 0:
        return check_result(
            "error",
            summary=f"The report shows no failures but pytest exited with {exit_code}; no pass is claimed.",
            reason_code="REPORT_INCONSISTENT",
            metrics=metrics,
            tool=report.get("tool"),
            details=details,
        )
    return check_result(
        "passed",
        summary=f"{counts['passed']} passed, {counts['skipped']} skipped.",
        metrics=metrics,
        tool=report.get("tool"),
        details=details,
    )


# ── lint / format / types ────────────────────────────────────────────────────


def lint(job: dict[str, Any], files: dict[str, bytes]) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    code, items = report.get("exit_code"), report.get("report")
    if code not in (0, 1) or not isinstance(items, list):
        return check_result(
            "error",
            summary=f"ruff failed to run (exit {code}).",
            reason_code="TOOL_ERROR",
            tool=report.get("tool"),
            details={"stderr_tail": _text(report.get("stderr_tail"), 4000)},
        )
    cwd = str(report.get("cwd") or "").rstrip("/") + "/"
    findings = []
    for item in items[:2000]:
        path = str(item.get("filename") or "")
        path = path[len(cwd) :] if cwd != "/" and path.startswith(cwd) else path
        loc = item.get("location") or {}
        end = item.get("end_location") or {}
        findings.append(
            finding(
                check_id="lint",
                rule=f"ruff.{item.get('code')}",
                category="lint",
                severity="low",
                confidence="high",
                kind="tool_result",
                title=f"{item.get('code')}: {_text(item.get('message'), 200)}",
                description=_text(item.get("message")),
                path=path,
                line_start=loc.get("row"),
                line_end=end.get("row"),
                recommendation="Fix the issue (Quality Guardian never rewrites code).",
                evidence={"tool": "ruff", "code": item.get("code")},
                extra=f"{item.get('code')}|{loc.get('column')}",
            )
        )
    if (code == 1) != bool(items):
        return check_result("error", summary="Inconsistent lint report.", reason_code="REPORT_INCONSISTENT")
    metrics = {"violations": len(items), "duration_ms": report.get("duration_ms")}
    details = {"config_files": report.get("config")}
    if items:
        return check_result(
            "failed",
            summary=f"{len(items)} lint violation(s).",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
            details=details,
        )
    return check_result(
        "passed", summary="No lint violations.", metrics=metrics, tool=report.get("tool"), details=details
    )


def format_check(job: dict[str, Any], files: dict[str, bytes]) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    code = report.get("exit_code")
    text = str(report.get("output_tail") or "") + "\n" + str(report.get("stderr_tail") or "")
    paths = sorted({m.group(1).strip() for m in re.finditer(r"Would reformat: (.+)", text)})
    if code not in (0, 1) or (code == 1 and not paths):
        return check_result(
            "error",
            summary=f"The formatter failed to run (exit {code}).",
            reason_code="TOOL_ERROR",
            tool=report.get("tool"),
            details={"output_tail": _text(text, 4000)},
        )
    findings = [
        finding(
            check_id="format",
            rule="format.would_reformat",
            category="format",
            severity="low",
            confidence="high",
            kind="tool_result",
            title="File is not formatted",
            description=f"{p} would be reformatted.",
            path=p,
            recommendation="Run the project's formatter locally; Quality Guardian never rewrites files.",
            evidence={"tool": "ruff format"},
        )
        for p in paths[:2000]
    ]
    metrics = {"unformatted_files": len(paths), "duration_ms": report.get("duration_ms")}
    if paths:
        return check_result(
            "failed",
            summary=f"{len(paths)} file(s) are not formatted.",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
        )
    return check_result("passed", summary="All files are formatted.", metrics=metrics, tool=report.get("tool"))


def typecheck(job: dict[str, Any], files: dict[str, bytes], third_party: set[str]) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    code = report.get("exit_code")
    errors: list[dict[str, Any]] = []
    import_errors: list[dict[str, Any]] = []
    for line in str(report.get("output_tail") or "").splitlines():
        m = _MYPY.match(line.strip())
        if not m or m.group("sev") != "error":
            continue
        item: dict[str, Any] = {
            "path": m.group("path"),
            "line": int(m.group("line")),
            "message": m.group("msg"),
            "code": m.group("code"),
        }
        mod = re.search(r'module named "([^"]+)"', item["message"])
        if (
            item["code"] in ("import-not-found", "import-untyped")
            and mod
            and mod.group(1).split(".")[0].lower().replace("_", "-") in third_party
        ):
            import_errors.append(item)
        else:
            errors.append(item)
    if code not in (0, 1) or (code == 1 and not errors and not import_errors):
        return check_result(
            "error",
            summary=f"mypy failed to run (exit {code}).",
            reason_code="TOOL_ERROR",
            tool=report.get("tool"),
            details={
                "stderr_tail": _text(report.get("stderr_tail"), 4000),
                "output_tail": _text(report.get("output_tail"), 4000),
            },
        )
    findings = [
        finding(
            check_id="typecheck",
            rule=f"mypy.{e['code'] or 'error'}",
            category="types",
            severity="medium",
            confidence="high",
            kind="tool_result",
            title=_text(e["message"], 200),
            description=_text(e["message"]),
            path=e["path"],
            line_start=e["line"],
            recommendation="Fix the type error.",
            evidence={"tool": "mypy", "code": e["code"]},
            extra=e["message"][:80],
        )
        for e in errors[:2000]
    ]
    metrics = {
        "errors": len(errors),
        "missing_third_party_stubs": len(import_errors),
        "duration_ms": report.get("duration_ms"),
    }
    if errors:
        return check_result(
            "failed",
            summary=f"{len(errors)} type error(s).",
            findings=findings,
            metrics=metrics,
            tool=report.get("tool"),
            details={"config_files": report.get("config")},
        )
    if import_errors:
        return check_result(
            "error",
            summary="Type checking could not complete: declared third-party packages are not installed in the sandbox.",
            reason_code="DEPENDENCIES_UNAVAILABLE",
            metrics=metrics,
            tool=report.get("tool"),
        )
    return check_result(
        "passed",
        summary="No type errors.",
        metrics=metrics,
        tool=report.get("tool"),
        details={"config_files": report.get("config")},
    )


def migrations_runtime(job: dict[str, Any], files: dict[str, bytes]) -> dict[str, Any]:
    decided = job_outcome(job) or _common(report := load_report(files))
    if decided:
        return decided
    assert report is not None
    steps = report.get("steps") or []
    failed = [s for s in steps if not s.get("ok")]
    db = report.get("database") or {}
    details = {
        "database": db,
        "steps": [{**s, "error": _text(s.get("error")), "trace_tail": _text(s.get("trace_tail"), 3000)} for s in steps],
    }
    findings = []
    for s in failed:
        missing = _MISSING_MODULE.search(str(s.get("error") or ""))
        if missing and s.get("step") == "upgrade_head":
            return check_result(
                "error",
                summary=f"Migrations could not be loaded: a required package is not installed ({missing.group(1)}).",
                reason_code="DEPENDENCIES_UNAVAILABLE",
                tool=report.get("tool"),
                details=details,
            )
        findings.append(
            finding(
                check_id="migrations_runtime",
                rule=f"migrations.{s.get('step')}_failed",
                category="migrations",
                severity="high",
                confidence="high",
                kind="tool_result",
                title=f"Migration step failed: {s.get('step')}",
                description=_text(s.get("error")),
                recommendation="Fix the migration so upgrade, downgrade and re-upgrade succeed.",
                evidence={"database": db},
                extra=str(s.get("step")),
            )
        )
    if not db.get("disposable"):
        return check_result(
            "error",
            summary="The database was not confirmed disposable; result discarded.",
            reason_code="DATABASE_NOT_DISPOSABLE",
        )
    if failed:
        return check_result(
            "failed",
            summary=f"{len(failed)} migration step(s) failed on a disposable "
            f"{db.get('engine')} {db.get('version')} database.",
            findings=findings,
            tool=report.get("tool"),
            details=details,
        )
    summary = f"Upgrade, downgrade and re-upgrade succeeded on a disposable {db.get('engine')} database."
    drift: dict[str, Any] = report.get("drift") or {"status": "not_checked"}
    details["drift"] = {"status": drift.get("status"), "detail": _text(drift.get("detail"), 2000)}
    if drift.get("status") == "drift":
        return check_result(
            "failed",
            summary=summary + " Model/migration drift was detected.",
            findings=[
                finding(
                    check_id="migrations_runtime",
                    rule="migrations.drift",
                    category="migrations",
                    severity="medium",
                    confidence="high",
                    kind="tool_result",
                    title="Models and migrations differ",
                    description=_text(drift.get("detail")),
                    recommendation="Generate a migration for the model changes.",
                )
            ],
            tool=report.get("tool"),
            details=details,
        )
    return check_result(
        "passed",
        summary=summary
        + {"no_drift": " No model/migration drift.", "check_error": " Drift could not be checked (see details)."}.get(
            str(drift.get("status")), " Drift not checked."
        ),
        tool=report.get("tool"),
        details=details,
    )
