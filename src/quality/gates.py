"""
Quality gate evaluation (Phase 7): a pure, deterministic function of the
resolved profile, the check results and the findings' current states.

Outcome precedence: FAIL > BLOCKED > INCOMPLETE > NOT_APPLICABLE > PASS.
- FAIL: a required check failed, or an open finding meets a gate rule.
- BLOCKED: a required check could not run because execution was prevented
  (sandbox unavailable, approval rejected, input integrity failure).
- INCOMPLETE: a required check produced no evidence (not supported, timed out,
  error, scan incomplete, no tests, ...), or conclusive coverage is too low.
- NOT_APPLICABLE: every required check is not applicable.
- PASS: every required check is conclusive and passing and nothing blocks.
A missing check is never a pass, and the score never decides the outcome.
"""

from typing import Any

from .contracts import CONCLUSIVE, CONFIDENCE_RANK, NEUTRAL, SEVERITY_RANK

GATE_POLICY_VERSION = "gate-1"


def _blocks(rule: dict[str, Any], f: dict[str, Any]) -> bool:
    if f["kind"] == "recommendation" or f["category"] != rule["category"]:
        return False
    if rule.get("kinds") and f["kind"] not in rule["kinds"]:
        return False
    return (
        SEVERITY_RANK[f["severity"]] >= SEVERITY_RANK[rule["min_severity"]]
        and CONFIDENCE_RANK[f["confidence"]] >= CONFIDENCE_RANK[rule.get("min_confidence") or "low"]
    )


def evaluate(
    resolved_profile: dict[str, Any],
    checks: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    *,
    blocked_reason: str | None = None,
) -> dict[str, Any]:
    required = [c["id"] for c in resolved_profile["checks"] if c["required"]]
    by_id = {c["check_id"]: c for c in checks}
    reasons: list[dict[str, Any]] = []
    missing_evidence, failed_checks, blocked_checks, neutral = [], [], [], []
    for cid in required:
        c = by_id.get(cid)
        status = c["status"] if c else "pending"
        if status == "failed":
            failed_checks.append(cid)
            reasons.append({"type": "required_check_failed", "check_id": cid, "summary": (c or {}).get("summary")})
        elif status == "blocked":
            blocked_checks.append(cid)
            reasons.append(
                {"type": "required_check_blocked", "check_id": cid, "reason_code": (c or {}).get("reason_code")}
            )
        elif status in NEUTRAL:
            neutral.append(cid)
        elif status not in CONCLUSIVE:
            missing_evidence.append(cid)
            reasons.append(
                {
                    "type": "required_check_without_evidence",
                    "check_id": cid,
                    "status": status,
                    "reason_code": (c or {}).get("reason_code"),
                }
            )
    blocking = []
    for f in findings:
        if f.get("state") in ("suppressed", "accepted_risk"):
            continue
        rule = next((r for r in resolved_profile["gate_rules"] if _blocks(r, f)), None)
        if rule is not None:
            blocking.append(
                {
                    "finding_id": f.get("id"),
                    "fingerprint": f["fingerprint"],
                    "category": f["category"],
                    "severity": f["severity"],
                    "confidence": f["confidence"],
                    "rule": f["rule"],
                    "gate_rule": rule,
                }
            )
    if blocking:
        reasons.append({"type": "blocking_findings", "count": len(blocking)})
    applicable = [cid for cid in required if cid not in neutral]
    conclusive = [cid for cid in applicable if by_id.get(cid, {}).get("status") in CONCLUSIVE]
    ratio = (len(conclusive) / len(applicable)) if applicable else 0.0
    if blocked_reason:
        reasons.insert(0, {"type": "run_blocked", "reason_code": blocked_reason})
    if failed_checks or blocking:
        outcome = "FAIL"
    elif blocked_checks or blocked_reason:
        outcome = "BLOCKED"
    elif missing_evidence or (applicable and ratio < resolved_profile["min_conclusive_ratio"]):
        outcome = "INCOMPLETE"
    elif not applicable:
        outcome = "NOT_APPLICABLE"
    else:
        outcome = "PASS"
    passed_required = [
        cid
        for cid in applicable
        if by_id.get(cid, {}).get("status") in ("passed", "completed")
        and not any(b["category"] == _category(cid) for b in blocking)
    ]
    score = round(100 * len(passed_required) / len(applicable)) if applicable else None
    return {
        "outcome": outcome,
        "policy_version": GATE_POLICY_VERSION,
        "profile": resolved_profile["key"],
        "required_checks": required,
        "failed_checks": failed_checks,
        "blocked_checks": blocked_checks,
        "checks_without_evidence": missing_evidence,
        "not_applicable_checks": neutral,
        "blocking_findings": blocking[:200],
        "blocking_findings_total": len(blocking),
        "conclusive_ratio": round(ratio, 4),
        "reasons": reasons,
        "score": {
            "value": score,
            "basis": "percentage of applicable required checks that are conclusive, passing and have no blocking "
            "findings in their category",
            "authoritative": False,
            "note": "Secondary indicator only. The gate outcome is decided by the rules above, never by the score.",
        },
    }


def _category(check_id: str) -> str:
    from .profiles import CHECKS

    return CHECKS[check_id].category if check_id in CHECKS else ""


def can_waive(resolved_profile: dict[str, Any], f: dict[str, Any], status: str) -> str | None:
    """None when allowed; otherwise why not. Suppression = false positive; accepted_risk = known, tolerated."""
    if status == "accepted_risk":
        if f["severity"] == "critical":
            return "Critical findings cannot be accepted as a risk; fix them or suppress a confirmed false positive."
        limit = resolved_profile.get("accept_risk_max_severity", "high")
        if SEVERITY_RANK[f["severity"]] > SEVERITY_RANK[limit]:
            return f"This profile allows accepting risk only up to severity '{limit}'."
    return None
