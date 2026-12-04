"""
Secret detection (Phase 7). Source is scanned as text; nothing is executed
and no detected value is ever stored, logged, emitted or reported: findings
carry the detector, file, line and confidence, with the value replaced by
"[redacted]". Finding identity never derives from the value.

Detectors build on the Phase 5 patterns with provider-specific formats
(high confidence) and generic assignments (medium/low confidence). A match is
a POTENTIAL exposure: nothing is verified against any provider, and no
detected credential is ever used.
"""

import re
from typing import Any

from src.project_intel.risks import _PLACEHOLDER

from .contracts import finding

CHECK = "secrets"
DETECTOR_VERSION = "secrets-1"

# (detector, regex, severity, confidence, value group)
DETECTORS: list[tuple[str, re.Pattern[str], str, str, int]] = [
    (
        "private_key",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----"),
        "critical",
        "high",
        0,
    ),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "high", "high", 0),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b"), "high", "high", 0),
    ("gitlab_token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"), "high", "high", 0),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "high", "high", 0),
    (
        "slack_webhook",
        re.compile(r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+"),
        "high",
        "high",
        0,
    ),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "high", "high", 0),
    ("stripe_secret_key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}\b"), "high", "high", 0),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"), "high", "high", 0),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b"), "high", "medium", 0),
    ("npm_token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"), "high", "high", 0),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "medium", "medium", 0),
    ("gcp_service_account", re.compile(r'"type"\s*:\s*"service_account"'), "high", "medium", 0),
    (
        "database_url_credentials",
        re.compile(
            r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|amqp)(?:\+\w+)?://[^\s:/@'\"]+:"
            r"([^\s@'\"]{3,})@"
        ),
        "high",
        "medium",
        1,
    ),
    (
        "generic_secret_assignment",
        re.compile(
            r"""(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|private[_-]?key|"""
            r"""client[_-]?secret)\b\s*[:=]\s*['"]([^'"\s]{8,})['"]"""
        ),
        "medium",
        "medium",
        1,
    ),
]
_TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__|fixtures?|examples?)(/|$)|(_test|\.test|\.spec)\.\w+$", re.I)
MAX_LINE = 4000


def redact(text: str) -> str:
    """Replaces every detected value in free text (log excerpts, failure messages) with [redacted]."""
    out = text
    for _, pattern, _, _, group in DETECTORS:

        def sub(m: re.Match[str], group: int = group) -> str:
            if group and m.group(group):
                return m.group(0).replace(m.group(group), "[redacted]")
            return "[redacted]"

        out = pattern.sub(sub, out)
    return out


def scan_text(path: str, text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    in_tests = bool(_TEST_PATH.search(path))
    for lineno, line in enumerate(text.splitlines(), 1):
        if len(line) > MAX_LINE:
            continue
        for detector, pattern, severity, confidence, group in DETECTORS:
            m = pattern.search(line)
            if not m:
                continue
            value = m.group(group) if group else m.group(0)
            if detector in ("generic_secret_assignment", "database_url_credentials") and _PLACEHOLDER.search(value):
                continue
            conf = confidence
            if in_tests and conf == "high":
                conf = "medium"  # fixtures often hold fake credentials: still reported, lower confidence
            elif in_tests:
                conf = "low"
            findings.append(
                finding(
                    check_id=CHECK,
                    rule=f"secret.{detector}",
                    category="secrets",
                    severity=severity,
                    confidence=conf,
                    kind="scanner_result" if confidence == "high" else "heuristic",
                    title=f"Potential secret: {detector.replace('_', ' ')}",
                    description=f"A value matching the '{detector}' detector appears on this line. The value is "
                    "redacted and was not verified or used. Treat it as exposed until confirmed otherwise.",
                    path=path,
                    line_start=lineno,
                    recommendation="If real: revoke and rotate it, remove it from history, and load it from a "
                    "secret store. If not: suppress the finding as a false positive with a reason.",
                    evidence={
                        "detector": detector,
                        "detector_version": DETECTOR_VERSION,
                        "value": "[redacted]",
                        "in_test_path": in_tests,
                    },
                    extra=detector,
                )
            )
            break  # one finding per line
    return findings


def scan(view: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Scans a SourceView: readable texts, plus secret-bearing files that are present but never read."""
    findings: list[dict[str, Any]] = []
    scanned = 0
    for f in view.files:
        if f.content_status == "secret_excluded":
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="secret.secret_bearing_file",
                    category="secrets",
                    severity="high",
                    confidence="medium",
                    kind="heuristic",
                    title="Secret-bearing file in the source",
                    description="A file whose name indicates credentials (e.g. .env, key material) is part of the "
                    "source. Its content was not read. Committed credential files are a common exposure.",
                    path=f.path,
                    recommendation="Remove the file from version control and history; rotate anything it held.",
                    evidence={
                        "detector": "secret_bearing_filename",
                        "detector_version": DETECTOR_VERSION,
                        "content_read": False,
                    },
                )
            )
    for path, text in sorted(view.texts.items()):
        scanned += 1
        findings += scan_text(path, text)
    return findings, {"files_scanned": scanned, "detectors": len(DETECTORS), "detector_version": DETECTOR_VERSION}
