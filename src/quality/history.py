"""
Quality history and comparison (Phase 7).

A finding is reported as RESOLVED only when the later run executed the check
that produced it conclusively, with the same rule set; otherwise it is
"not re-verified" (absence of evidence is not evidence of a fix). Flaky-test
signals need repeat evidence: the same test with different outcomes on the
same input revision.
"""

from typing import Any

from .contracts import CONCLUSIVE


def compare(
    base: dict[str, Any],
    head: dict[str, Any],
    base_checks: list[dict[str, Any]],
    head_checks: list[dict[str, Any]],
    base_findings: list[dict[str, Any]],
    head_findings: list[dict[str, Any]],
) -> dict[str, Any]:
    same_rules = base.get("guardian_version") == head.get("guardian_version")
    same_profile = base.get("profile_id") == head.get("profile_id")
    same_input = base.get("revision_sha256") == head.get("revision_sha256")
    head_status = {c["check_id"]: c for c in head_checks}
    base_fps = {f["fingerprint"]: f for f in base_findings}
    head_fps = {f["fingerprint"]: f for f in head_findings}
    resolved, unverified = [], []
    for fp, f in base_fps.items():
        if fp in head_fps:
            continue
        c = head_status.get(f["check_id"])
        if same_rules and c is not None and c["status"] in CONCLUSIVE:
            resolved.append(_brief(f))
        else:
            unverified.append(
                {
                    **_brief(f),
                    "why": "the check did not run conclusively in the later run"
                    if c is None or c["status"] not in CONCLUSIVE
                    else "different rule set version",
                }
            )
    checks = []
    base_status = {c["check_id"]: c for c in base_checks}
    for cid in sorted(set(base_status) | set(head_status)):
        b, h = base_status.get(cid), head_status.get(cid)
        checks.append(
            {
                "check_id": cid,
                "base": b["status"] if b else None,
                "head": h["status"] if h else None,
                "changed": (b or {}).get("status") != (h or {}).get("status"),
            }
        )
    return {
        "base_run_id": base["id"],
        "head_run_id": head["id"],
        "comparable": same_profile and same_rules,
        "same_input": same_input,
        "notes": [
            n
            for n in (
                None if same_profile else "different profiles: check sets differ",
                None if same_rules else "different Quality Guardian rule versions: resolution cannot be verified",
            )
            if n
        ],
        "findings": {
            "new": [_brief(f) for fp, f in head_fps.items() if fp not in base_fps][:500],
            "persisting": [_brief(f) for fp, f in head_fps.items() if fp in base_fps][:500],
            "resolved": resolved[:500],
            "not_reverified": unverified[:500],
        },
        "checks": checks,
        "tests": test_changes(_cases(base_checks), _cases(head_checks), same_input),
        "gates": {"base": base.get("gate_outcome"), "head": head.get("gate_outcome")},
    }


def _brief(f: dict[str, Any]) -> dict[str, Any]:
    return {k: f.get(k) for k in ("fingerprint", "check_id", "rule", "severity", "title", "path", "line_start")}


def _cases(checks: list[dict[str, Any]]) -> dict[str, str]:
    c = next((c for c in checks if c["check_id"] == "tests"), None)
    return {x["id"]: x["outcome"] for x in ((c or {}).get("details") or {}).get("cases", [])}


def test_changes(base: dict[str, str], head: dict[str, str], same_input: bool) -> dict[str, Any]:
    newly_failing = sorted(t for t, o in head.items() if o in ("failed", "error") and base.get(t) == "passed")
    newly_passing = sorted(t for t, o in head.items() if o == "passed" and base.get(t) in ("failed", "error"))
    return {
        "newly_failing": newly_failing[:500],
        "newly_passing": newly_passing[:500],
        # Same input, different outcome: the test's result is not deterministic (repeat evidence).
        "flaky_signals": sorted(newly_failing + newly_passing)[:500] if same_input else [],
    }
