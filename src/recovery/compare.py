"""
Baseline comparison and verification outcome (Phase 8).

Findings are matched across the baseline and repaired runs by check, rule,
path and *mapped* line: the approved patch tells exactly how line numbers
move, so findings below an edit are not mistaken for new ones. Test findings
match by test id. A baseline finding counts as resolved only if its check
re-ran conclusively in the repaired run; otherwise it is "not re-verified".

VERIFIED requires: comparable runs, a completed verification run on exactly
the expected repaired revision, conclusive evidence for every required check,
every target resolved, no new blocking finding or check regression, and a
passing gate. Anything less is reported as such; the score is never used.
"""

from typing import Any

from src.quality.contracts import CONCLUSIVE

from .patches import line_map


def _region(maps: dict[str, Any], path: str | None, line: int | None) -> tuple[int, int] | str | None:
    if path is None or path not in maps:
        return "unchanged"
    spans = maps[path]
    if spans == "deleted":
        return None
    if line is None:
        return "unchanged"
    offset = 0
    for start, old_len, new_len in spans:
        if line < start:
            break
        if line < start + old_len:
            lo = start + offset
            return (lo, lo + max(new_len, 1) - 1)
        offset += new_len - old_len
    return (line + offset, line + offset)


def _test_id(f: dict[str, Any]) -> str | None:
    return (f.get("evidence") or {}).get("test_id")


def compare(
    *,
    patch: dict[str, Any],
    base_meta: dict[str, Any] | None,
    head_meta: dict[str, Any],
    base_checks: list[dict[str, Any]],
    head_checks: list[dict[str, Any]],
    base_findings: list[dict[str, Any]],
    head_findings: list[dict[str, Any]],
    target_ids: list[str],
) -> dict[str, Any]:
    maps = line_map(patch)
    limitations: list[str] = []
    comparable = base_meta is not None
    if base_meta is None:
        limitations.append("no baseline quality run: regressions cannot be detected against a baseline")
    else:
        if base_meta["profile_key"] != head_meta["profile_key"]:
            comparable = False
            limitations.append("baseline and verification used different profiles")
        if base_meta["guardian_version"] != head_meta["guardian_version"]:
            comparable = False
            limitations.append("baseline and verification used different Quality Guardian rule versions")
        if base_meta["status"] != "completed":
            comparable = False
            limitations.append("the baseline run did not complete")
    head_conclusive = {c["check_id"] for c in head_checks if c["status"] in CONCLUSIVE}
    unmatched_head = list(head_findings)
    resolved, remaining, not_reverified, severity_changes = [], [], [], []

    def take(match: Any) -> dict[str, Any] | None:
        for h in unmatched_head:
            if match(h):
                unmatched_head.remove(h)
                return h
        return None

    for b in base_findings:
        tid = _test_id(b)
        if tid:
            h = take(lambda h, b=b, tid=tid: h["check_id"] == b["check_id"] and _test_id(h) == tid)
        else:
            region = _region(maps, b.get("path"), b.get("line_start"))
            if region == "unchanged":
                h = take(
                    lambda h, b=b: (
                        h["fingerprint"] == b["fingerprint"]
                        or (
                            h["check_id"] == b["check_id"]
                            and h["rule"] == b["rule"]
                            and h.get("path") == b.get("path")
                            and h.get("line_start") == b.get("line_start")
                            and h.get("path") not in maps
                        )
                    )
                )
            elif region is None:
                h = None
            else:
                assert isinstance(region, tuple)
                lo, hi = region
                h = take(
                    lambda h, b=b, lo=lo, hi=hi: (
                        h["check_id"] == b["check_id"]
                        and h["rule"] == b["rule"]
                        and h.get("path") == b.get("path")
                        and h.get("line_start") is not None
                        and lo <= h["line_start"] <= hi
                    )
                )
        entry = {
            k: b.get(k) for k in ("id", "fingerprint", "check_id", "rule", "severity", "title", "path", "line_start")
        }
        if h is not None:
            remaining.append({**entry, "repaired_finding_id": h["id"]})
            if h["severity"] != b["severity"]:
                severity_changes.append({**entry, "from": b["severity"], "to": h["severity"]})
        elif b["check_id"] in head_conclusive:
            resolved.append(entry)
        else:
            not_reverified.append({**entry, "why": "the check did not re-run conclusively"})
    new = [
        {
            k: h.get(k)
            for k in ("id", "fingerprint", "check_id", "rule", "severity", "kind", "title", "path", "line_start")
        }
        for h in unmatched_head
    ]
    base_status = {c["check_id"]: c["status"] for c in base_checks}
    check_changes, regressions, incomplete = [], [], []
    for c in head_checks:
        before = base_status.get(c["check_id"])
        check_changes.append({"check_id": c["check_id"], "base": before, "repaired": c["status"]})
        if before in ("passed", "completed") and c["status"] == "failed":
            regressions.append({"check_id": c["check_id"], "from": before, "to": "failed"})
        if c["status"] not in CONCLUSIVE and c["status"] != "not_applicable":
            incomplete.append({"check_id": c["check_id"], "status": c["status"], "reason_code": c.get("reason_code")})
    resolved_ids = {r["id"] for r in resolved}
    remaining_ids = {r["id"] for r in remaining}
    targets = [
        {
            "finding_id": t,
            "result": "resolved" if t in resolved_ids else "remaining" if t in remaining_ids else "not_reverified",
        }
        for t in target_ids
    ]
    return {
        "schema": "buildsphere.recovery-comparison/1",
        "comparable": comparable,
        "limitations": limitations,
        "baseline_run_id": base_meta["id"] if base_meta else None,
        "verification_run_id": head_meta["id"],
        "targets": targets,
        "resolved": resolved[:500],
        "remaining": remaining[:500],
        "not_reverified": not_reverified[:500],
        "new": new[:500],
        "severity_changes": severity_changes[:200],
        "check_changes": check_changes,
        "check_regressions": regressions,
        "incomplete_checks": incomplete,
    }


def outcome(
    cmp: dict[str, Any], *, head_meta: dict[str, Any], expected_revision: str, blocking_fingerprints: set[str]
) -> dict[str, Any]:
    reasons: list[str] = []

    def result(value: str) -> dict[str, Any]:
        return {"outcome": value, "reasons": reasons}

    if head_meta["status"] != "completed":
        reasons.append(f"the verification run is {head_meta['status']}")
        return result("INCOMPLETE_VERIFICATION")
    if head_meta["revision_sha256"] != expected_revision:
        reasons.append("the verification input does not match the repaired revision")
        return result("INCOMPLETE_VERIFICATION")
    blocking_new = [n for n in cmp["new"] if n["fingerprint"] in blocking_fingerprints or n["kind"] == "tool_result"]
    if blocking_new:
        reasons.append(
            f"{len(blocking_new)} new finding(s) introduced: "
            + ", ".join(f"{n['rule']} at {n['path']}:{n['line_start']}" for n in blocking_new[:5])
        )
    if cmp["check_regressions"]:
        reasons.append("check regressions: " + ", ".join(r["check_id"] for r in cmp["check_regressions"]))
    if blocking_new or cmp["check_regressions"]:
        return result("FAILED_VERIFICATION")
    if not cmp["comparable"] and cmp["baseline_run_id"] is not None:
        reasons.append("the runs are not comparable: " + "; ".join(cmp["limitations"]))
        return result("INCOMPLETE_VERIFICATION")
    results = [t["result"] for t in cmp["targets"]]
    if any(r == "not_reverified" for r in results):
        reasons.append("some target findings were not re-verified conclusively")
        return result("INCOMPLETE_VERIFICATION")
    if results and all(r == "remaining" for r in results):
        reasons.append("no target finding was resolved")
        return result("FAILED_VERIFICATION")
    if any(r == "remaining" for r in results):
        reasons.append("some target findings remain")
        return result("PARTIALLY_VERIFIED")
    gate = head_meta.get("gate_outcome")
    if gate in ("INCOMPLETE", "BLOCKED", "NOT_APPLICABLE", None):
        reasons.append(f"the quality gate is {gate}: required evidence is missing")
        return result("INCOMPLETE_VERIFICATION")
    if not results:
        reasons.append("the case has no target finding to confirm as resolved")
        return result("NEEDS_HUMAN_REVIEW")
    if gate != "PASS":
        reasons.append("targets resolved, but the quality gate does not pass (other blocking issues remain)")
        return result("PARTIALLY_VERIFIED")
    reasons.append("all targets resolved, no regressions, quality gate PASS on the repaired revision")
    return result("VERIFIED")
