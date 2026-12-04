"""
Technical-debt and static security signals (Phase 5). Deterministic rules
over the analysis results; every finding has a stable id, a rule, severity,
confidence, evidence (path + line) and a recommendation.

These are STATIC INDICATORS, not verified vulnerabilities, and this is not a
security audit. Secret-like values are never stored or shown: findings say
what kind of value was found where, with the value replaced by "[redacted]".
"""

import hashlib
import re
from collections import defaultdict
from typing import Any

SECRET_PATTERNS = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "generic_secret_assignment",
        re.compile(
            r"""(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|private[_-]?key)\b"""
            r"""\s*[:=]\s*['"]([^'"\s]{8,})['"]"""
        ),
    ),
]
_PLACEHOLDER = re.compile(
    r"(?i)(change[-_]?me|example|placeholder|dummy|sample|your[-_]|xxx+|\*{3,}|<[^>]+>|\$\{|"
    r"\{\{|redacted|test|fake|secret_here|todo|null|none|password$)"
)

RULES: dict[str, tuple[str, str, str, str, str]] = {
    # rule: (category, severity, confidence, title, recommendation)
    "hardcoded_secret": (
        "security",
        "high",
        "medium",
        "Secret-like value in source",
        "Confirm whether this is a real credential; if so, rotate it and load it from a secret store.",
    ),
    "dynamic_execution": (
        "security",
        "high",
        "high",
        "Dynamic code execution",
        "Avoid eval/exec on any data that can be influenced externally.",
    ),
    "unsafe_deserialization": (
        "security",
        "high",
        "medium",
        "Potentially unsafe deserialization",
        "Do not deserialize untrusted data with pickle/marshal/yaml.load; use safe formats.",
    ),
    "shell_execution": (
        "security",
        "medium",
        "medium",
        "Shell command execution",
        "Prefer argument lists without shell=True and validate any interpolated input.",
    ),
    "sql_string_construction": (
        "security",
        "medium",
        "medium",
        "SQL built with string formatting",
        "Use parameterized queries; check whether any part of the string is user input.",
    ),
    "tls_verification_disabled": (
        "security",
        "medium",
        "high",
        "TLS certificate verification disabled",
        "Enable verification; use a custom CA bundle if needed.",
    ),
    "debug_enabled": (
        "configuration",
        "medium",
        "medium",
        "Debug mode enabled in source",
        "Make debug mode environment-driven and off by default.",
    ),
    "swallowed_exception": (
        "maintainability",
        "low",
        "high",
        "Exception caught and silently ignored",
        "Log or handle the error, or narrow the exception type.",
    ),
    "bare_except": (
        "maintainability",
        "low",
        "high",
        "Bare except clause",
        "Catch specific exceptions; a bare except also traps KeyboardInterrupt/SystemExit.",
    ),
    "large_function": (
        "maintainability",
        "low",
        "high",
        "Very large function",
        "Consider splitting it into smaller, testable units.",
    ),
    "large_module": ("maintainability", "low", "high", "Very large module", "Consider splitting by responsibility."),
    "circular_dependency": (
        "architecture",
        "medium",
        "high",
        "Circular module dependency",
        "Break the cycle by extracting shared code or inverting a dependency.",
    ),
    "high_fan_in": (
        "architecture",
        "info",
        "high",
        "Module imported by many others",
        "Changes here have wide impact; keep its interface stable and well tested.",
    ),
    "high_fan_out": (
        "architecture",
        "low",
        "high",
        "Module depends on many others",
        "High coupling; consider whether it has too many responsibilities.",
    ),
    "duplicate_code": (
        "maintainability",
        "low",
        "medium",
        "Identical function bodies in several places",
        "Consider extracting a shared implementation.",
    ),
    "sparse_tests": (
        "testing",
        "medium",
        "low",
        "Few test files relative to source files",
        "Review test coverage for the main modules (coverage was not measured).",
    ),
    "unpinned_dependency": (
        "dependencies",
        "low",
        "high",
        "Dependency without a pinned version",
        "Pin versions or commit a lockfile for reproducible builds.",
    ),
    "wildcard_dependency": (
        "dependencies",
        "medium",
        "high",
        "Dependency allows any version",
        "Constrain the version range.",
    ),
    "url_dependency": (
        "dependencies",
        "medium",
        "medium",
        "Dependency fetched from a URL or VCS",
        "Review the source; such dependencies bypass registry provenance.",
    ),
    "dynamic_manifest": (
        "dependencies",
        "info",
        "high",
        "Executable dependency manifest (not analyzed)",
        "setup.py is code; declare metadata in pyproject.toml so it can be read statically.",
    ),
    "invalid_manifest": ("dependencies", "low", "high", "Manifest could not be parsed", "Check the file's syntax."),
    "scattered_configuration": (
        "configuration",
        "info",
        "low",
        "Environment variables read in many modules",
        "Centralize configuration loading and validation.",
    ),
}

LARGE_MODULE_LINES = 1000
FAN_IN_THRESHOLD = 15
FAN_OUT_THRESHOLD = 15


def finding_id(rule: str, path: str, line: int | None, extra: str = "") -> str:
    return hashlib.sha256(f"{rule}|{path}|{line}|{extra}".encode()).hexdigest()[:20]


def _line_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) else None


def _finding(
    rule: str, evidence: list[dict[str, Any]], description: str, extra: str = "", severity: str | None = None
) -> dict[str, Any]:
    category, default_severity, confidence, title, recommendation = RULES[rule]
    first = evidence[0] if evidence else {"path": "", "line": None}
    return {
        "finding_id": finding_id(rule, str(first.get("path") or ""), _line_or_none(first.get("line")), extra),
        "rule": rule,
        "category": category,
        "severity": severity or default_severity,
        "confidence": confidence,
        "title": title,
        "description": description[:1000],
        "recommendation": recommendation,
        "evidence": evidence[:20],
        "static_indicator": True,
    }


def scan_secrets(path: str, text: str) -> list[dict[str, Any]]:
    findings = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if len(line) > 2000:
            continue
        for kind, pattern in SECRET_PATTERNS:
            m = pattern.search(line)
            if not m:
                continue
            value = m.group(2) if kind == "generic_secret_assignment" else m.group(0)
            if kind == "generic_secret_assignment" and _PLACEHOLDER.search(value):
                continue
            findings.append(
                _finding(
                    "hardcoded_secret",
                    [{"path": path, "line": lineno, "kind": kind, "value": "[redacted]"}],
                    f"A value matching the '{kind}' pattern appears on this line (value redacted).",
                    extra=kind,
                )
            )
            break
    return findings


def analyze(
    static: list[dict[str, Any]],
    texts: dict[str, str],
    dependencies: list[dict[str, Any]],
    architecture: dict[str, Any],
    inventory: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(texts):
        out += scan_secrets(path, texts[path])
    for f in static:
        for s in f["signals"]:
            out.append(_finding(s["rule"], [{"path": f["path"], "line": s["line"]}], s["detail"]))
        if f["lines"] > LARGE_MODULE_LINES and f["support"] != "inventory_only":
            out.append(_finding("large_module", [{"path": f["path"], "line": 1}], f"{f['lines']} lines"))
    for cycle in architecture["coupling"]["cycles"]:
        out.append(
            _finding(
                "circular_dependency",
                [{"path": p, "line": None} for p in cycle],
                "Import cycle: " + " -> ".join(cycle[:10]) + (" ..." if len(cycle) > 10 else ""),
                extra="|".join(cycle),
            )
        )
    for item in architecture["coupling"]["highest_fan_in"]:
        if item["imported_by"] >= FAN_IN_THRESHOLD:
            out.append(
                _finding(
                    "high_fan_in", [{"path": item["path"], "line": None}], f"Imported by {item['imported_by']} modules"
                )
            )
    for item in architecture["coupling"]["highest_fan_out"]:
        if item["imports"] >= FAN_OUT_THRESHOLD:
            out.append(
                _finding(
                    "high_fan_out",
                    [{"path": item["path"], "line": None}],
                    f"Imports {item['imports']} internal modules",
                )
            )
    bodies: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in static:
        for sym in f["symbols"]:
            if sym.get("body_hash"):
                bodies[sym["body_hash"]].append(
                    {"path": f["path"], "line": sym["line_start"], "symbol": sym["qualname"]}
                )
    for digest, locations in sorted(bodies.items()):
        if len({loc["path"] for loc in locations}) > 1:
            out.append(
                _finding(
                    "duplicate_code",
                    sorted(locations, key=lambda x: (x["path"], x["line"])),
                    f"{len(locations)} functions share an identical body",
                    extra=digest,
                )
            )
    overview = architecture["overview"]
    if overview["source_files"] >= 10 and overview["test_files"] * 10 < overview["source_files"]:
        out.append(
            _finding(
                "sparse_tests",
                [{"path": "", "line": None}],
                f"{overview['test_files']} test files for {overview['source_files']} source files",
            )
        )
    env_readers = sorted(
        {f["path"] for f in static for c in f["calls"] if c["callee"] in ("os.getenv", "os.environ.get", "getenv")}
    )
    if len(env_readers) > 5:
        out.append(
            _finding(
                "scattered_configuration",
                [{"path": p, "line": None} for p in env_readers],
                f"{len(env_readers)} modules read environment variables directly",
            )
        )
    for manifest in dependencies:
        if manifest.get("kind") == "dynamic":
            out.append(
                _finding("dynamic_manifest", [{"path": manifest["manifest"], "line": None}], manifest.get("note", ""))
            )
        if manifest.get("kind") == "invalid":
            out.append(
                _finding("invalid_manifest", [{"path": manifest["manifest"], "line": None}], manifest.get("error", ""))
            )
        for d in manifest.get("dependencies", []):
            spec = (d.get("spec") or "").strip()
            ev = [{"path": d["manifest"], "line": d["line"], "dependency": d["name"]}]
            if spec in ("*", "latest", "x"):
                out.append(_finding("wildcard_dependency", ev, f"{d['name']}: '{spec}'", extra=d["name"]))
            elif spec.startswith(("git+", "http:", "https:", "file:", "github:")):
                out.append(_finding("url_dependency", ev, f"{d['name']} comes from a URL/VCS", extra=d["name"]))
            elif (
                d["ecosystem"] == "pypi"
                and d["scope"] == "runtime"
                and not d["pinned"]
                and d["manifest"].rsplit("/", 1)[-1].lower().startswith("requirements")
            ):
                out.append(
                    _finding("unpinned_dependency", ev, f"{d['name']} {spec or '(no version)'}", extra=d["name"])
                )
    unique = {f["finding_id"]: f for f in out}
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    return sorted(unique.values(), key=lambda f: (order[f["severity"]], f["rule"], f["finding_id"]))
