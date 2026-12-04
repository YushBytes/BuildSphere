"""
Deterministic failure classification (Phase 8) from actual Quality Guardian
evidence: finding rules and kinds, check statuses and reason codes. No model
is consulted. Environment and infrastructure failures are kept apart from
source defects: they are never answered with a source patch.
"""

from typing import Any

from .contracts import CATEGORIES, NOT_SOURCE_REPAIRABLE

_ENV_REASONS = {
    "DEPENDENCIES_UNAVAILABLE",
    "TOOL_UNAVAILABLE",
    "IMAGE_NOT_CONFIGURED",
    "SCAN_INCOMPLETE",
    "VERSIONS_UNKNOWN",
    "FEED_UNAVAILABLE",
    "PARTIAL_COVERAGE",
    "FRAMEWORK_NOT_SUPPORTED",
    "ECOSYSTEM_NOT_SUPPORTED",
    "NO_TESTS_FOUND",
    "NO_TESTS_COLLECTED",
    "TOOL_ERROR",
    "REPORT_MISSING",
    "REPORT_UNPARSEABLE",
    "DATABASE_NOT_DISPOSABLE",
}
_RESOURCE_REASONS = {"MEMORY_LIMIT_EXCEEDED", "DEADLINE_EXCEEDED", "TOOL_TIMEOUT", "OUTPUT_LIMIT_EXCEEDED"}
_SANDBOX_REASONS = {
    "SANDBOX_UNAVAILABLE",
    "RUNTIME_PROFILE_UNAVAILABLE",
    "RUNTIME_UNAVAILABLE",
    "SANDBOX_DISABLED",
    "RUNTIME_ERROR",
    "JOB_MISSING",
    "PLAN_APPROVAL_MISMATCH",
}
_SEVERITY_ORDER = ("critical", "high", "medium", "low", "info")


def for_finding(f: dict[str, Any]) -> str:
    check, rule = f["check_id"], f["rule"]
    if check == "build":
        return "SYNTAX_ERROR" if rule == "build.syntax_error" else "BUILD_FAILURE"
    if check == "tests":
        return "TEST_COLLECTION_ERROR" if rule == "tests.collection_error" else "TEST_FAILURE"
    return {
        "lint": "LINT_ERROR",
        "format": "FORMATTING_ERROR",
        "typecheck": "TYPE_ERROR",
        "dependency_vulnerabilities": "DEPENDENCY_ISSUE",
        "secrets": "SECRET_EXPOSURE",
        "sast": "SECURITY_FINDING",
        "api_contract": "API_CONTRACT_VIOLATION",
        "migrations_static": "MIGRATION_FAILURE",
        "migrations_runtime": "MIGRATION_FAILURE",
        "architecture": "ARCHITECTURE_VIOLATION",
    }.get(check, "UNKNOWN")


def for_check(c: dict[str, Any]) -> tuple[str, str]:
    """(category, basis) for a check-level failure without a specific finding."""
    reason, status = c.get("reason_code") or "", c["status"]
    if status == "blocked" or reason in _SANDBOX_REASONS:
        return "SANDBOX_FAILURE", f"check {c['check_id']} was blocked ({reason or status})"
    if status == "timed_out" or reason in _RESOURCE_REASONS:
        return "RESOURCE_LIMIT", f"check {c['check_id']} hit a sandbox limit ({reason or status})"
    if reason in _ENV_REASONS or status in ("not_supported", "incomplete", "error"):
        return "ENVIRONMENT_FAILURE", f"check {c['check_id']} produced no verdict ({reason or status})"
    if status == "failed":
        return {
            "build": "BUILD_FAILURE",
            "tests": "TEST_FAILURE",
            "lint": "LINT_ERROR",
            "format": "FORMATTING_ERROR",
            "typecheck": "TYPE_ERROR",
            "migrations_runtime": "MIGRATION_FAILURE",
        }.get(c["check_id"], "UNKNOWN"), f"check {c['check_id']} failed"
    return "UNKNOWN", f"check {c['check_id']} is {status}"


def classify(
    findings: list[dict[str, Any]], checks: list[dict[str, Any]], *, reported_category: str | None = None
) -> dict[str, Any]:
    """
    One primary category for the case. Findings win over check-level signals; an environment signal on the
    same check as a finding is recorded as a factor. A reported (manual) category is kept as unverified.
    """
    per_target = []
    for f in findings:
        per_target.append(
            {
                "kind": "finding",
                "id": f["id"],
                "category": for_finding(f),
                "check_id": f["check_id"],
                "rule": f["rule"],
                "severity": f["severity"],
                "basis": f["kind"],
            }
        )
    env_factors = []
    for c in checks:
        cat, why = for_check(c)
        per_target.append(
            {
                "kind": "check",
                "id": c["check_id"],
                "category": cat,
                "check_id": c["check_id"],
                "status": c["status"],
                "reason_code": c.get("reason_code"),
                "basis": why,
            }
        )
        if cat in NOT_SOURCE_REPAIRABLE:
            env_factors.append(why)
    categories = [t["category"] for t in per_target]
    if not per_target:
        primary = reported_category if reported_category in CATEGORIES else "UNKNOWN"
        verified = False
    else:
        source = [c for c in categories if c not in NOT_SOURCE_REPAIRABLE and c != "UNKNOWN"]
        primary = source[0] if source else categories[0]
        verified = True
    mixed = len(set(categories)) > 1
    severities = [t.get("severity") for t in per_target if t.get("severity")]
    severity = next((s for s in _SEVERITY_ORDER if s in severities), "high" if per_target else "medium")
    return {
        "category": primary,
        "verified": verified,
        "basis": "Quality Guardian evidence"
        if verified
        else ("category reported by a person (unverified)" if reported_category else "no evidence"),
        "targets": per_target,
        "mixed_categories": mixed,
        "environment_factors": env_factors,
        "source_repairable": primary not in NOT_SOURCE_REPAIRABLE and primary != "UNKNOWN",
        "severity": severity,
    }
