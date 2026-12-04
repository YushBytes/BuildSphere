"""
Quality Guardian contracts (Phase 7, ADR-016).

Vocabulary shared by every check, the gate and the reports. The central rule:
a check's status says what was *verified*; anything that was not verified is
reported as such (not_applicable, not_supported, incomplete, error,
timed_out, blocked, cancelled) and is never counted as a pass.
"""

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_RUN = "buildsphere.quality-run/1"
SCHEMA_REPORT = "buildsphere.quality-report/1"
SCHEMA_PLAN = "buildsphere.quality-plan/1"
GUARDIAN_VERSION = "qg-1.0"  # analyzer/rule-set version recorded on every run, check and finding

# ── check statuses ───────────────────────────────────────────────────────────
#: Execution checks (build, tests, lint, ...) end in passed/failed when a tool produced a verdict.
#: Analysis checks (secrets, SAST, ...) end in `completed`: their verdict comes from findings and gate rules.
CONCLUSIVE = frozenset({"passed", "failed", "completed"})
NEUTRAL = frozenset({"not_applicable"})  # nothing to verify (e.g. no migrations in the project)
NO_EVIDENCE = frozenset({"not_supported", "incomplete", "error", "timed_out", "cancelled", "pending", "running"})
CHECK_STATUSES = frozenset({*CONCLUSIVE, *NEUTRAL, *NO_EVIDENCE, "blocked"})

# ── findings ─────────────────────────────────────────────────────────────────
SEVERITIES = ("critical", "high", "medium", "low", "info")
SEVERITY_RANK = {s: i for i, s in enumerate(reversed(SEVERITIES))}  # info=0 ... critical=4
CONFIDENCES = ("high", "medium", "low")
CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}
#: How a finding was established (reports keep these apart).
EVIDENCE_KINDS = (
    "tool_result",  # reported by a tool that ran in the sandbox (test failure, lint error, type error)
    "scanner_result",  # matched against an advisory database / exact detector (known vulnerability, key format)
    "static_indicator",  # deterministic AST/manifest rule: the pattern exists; exploitability is not verified
    "heuristic",  # regex or naming heuristic: plausible, needs investigation
    "policy_violation",  # violates a configured policy (architecture, migration graph)
    "recommendation",  # advice; never blocks a gate
)
CATEGORIES = (
    "build",
    "tests",
    "lint",
    "format",
    "types",
    "dependencies",
    "secrets",
    "security",
    "api",
    "migrations",
    "architecture",
    "accessibility",
    "performance",
)
FINDING_STATES = ("new", "existing", "suppressed", "accepted_risk")


def fingerprint(check_id: str, rule: str, path: str | None, line: int | None, extra: str = "") -> str:
    """Stable identity of a finding across runs (never derived from secret values)."""
    raw = f"{check_id}|{rule}|{path or ''}|{line if line is not None else ''}|{extra}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def finding(
    *,
    check_id: str,
    rule: str,
    category: str,
    severity: str,
    confidence: str,
    kind: str,
    title: str,
    description: str,
    path: str | None = None,
    line_start: int | None = None,
    line_end: int | None = None,
    recommendation: str = "",
    evidence: dict[str, Any] | None = None,
    extra: str = "",
) -> dict[str, Any]:
    assert severity in SEVERITIES and confidence in CONFIDENCES and kind in EVIDENCE_KINDS and category in CATEGORIES
    return {
        "fingerprint": fingerprint(check_id, rule, path, line_start, extra),
        "check_id": check_id,
        "rule": rule,
        "rule_version": GUARDIAN_VERSION,
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "kind": kind,
        "title": title[:300],
        "description": description[:2000],
        "path": path,
        "line_start": line_start,
        "line_end": line_end if line_end is not None else line_start,
        "recommendation": recommendation[:1000],
        "evidence": evidence or {},
    }


def check_result(
    status: str,
    *,
    summary: str,
    reason_code: str | None = None,
    findings: list[dict[str, Any]] | None = None,
    metrics: dict[str, Any] | None = None,
    tool: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assert status in CHECK_STATUSES, status
    return {
        "status": status,
        "summary": summary[:1000],
        "reason_code": reason_code,
        "findings": findings or [],
        "metrics": metrics or {},
        "tool": tool or {},
        "details": details or {},
    }


# ── run request ──────────────────────────────────────────────────────────────


class QualityRunRequest(BaseModel):
    """What a quality run evaluates: exactly one immutable input, a profile and an optional baseline."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    profile: Literal["quick", "standard", "comprehensive"] = "standard"
    profile_version: int = Field(default=1, ge=1)
    baseline_run_id: str | None = Field(default=None, min_length=1, max_length=36)
    commit_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")

    @model_validator(mode="after")
    def _one_input(self) -> "QualityRunRequest":
        if (self.snapshot_id is None) == (self.workspace_id is None):
            raise ValueError("provide exactly one of snapshot_id or workspace_id")
        if self.workspace_id is not None and self.workspace_revision is None:
            raise ValueError("workspace_revision is required with workspace_id (the exact revision to verify)")
        if self.snapshot_id is not None and self.workspace_revision is not None:
            raise ValueError("workspace_revision applies only to workspace inputs")
        return self
