"""
Recovery reports (Phase 8): JSON + Markdown, stored as artifacts. Every report
separates verified observations (Quality Guardian evidence, hashes, sandbox
results) from AI-generated hypotheses, and states limitations explicitly.
"""

from typing import Any

from .contracts import RECOVERY_VERSION, SCHEMA_REPORT


def build(
    case: dict[str, Any],
    proposal: dict[str, Any] | None,
    approvals: list[dict[str, Any]],
    attempt: dict[str, Any] | None,
    events: list[dict[str, Any]],
    kind: str,
) -> dict[str, Any]:
    diagnosis = case.get("diagnosis") or {}
    comparison = (attempt or {}).get("comparison") or {}
    limitations = list(comparison.get("limitations") or [])
    if diagnosis.get("hypotheses"):
        limitations.append("Root-cause hypotheses are AI-generated and unverified.")
    limitations += [f"check {c['check_id']} is {c['status']}" for c in comparison.get("incomplete_checks", [])]
    return {
        "schema": SCHEMA_REPORT,
        "recovery_version": RECOVERY_VERSION,
        "kind": kind,
        "summary": {
            "case_id": case["id"],
            "state": case["state"],
            "outcome": case.get("outcome"),
            "category": case["category"],
            "severity": case["severity"],
            "origin": case["origin"],
            "description": case["description"][:2000],
        },
        "original_revision": {
            "snapshot_id": case["snapshot_id"],
            "base_workspace_id": case["base_workspace_id"],
            "revision_sha256": case["base_revision_sha256"],
        },
        "quality_run_id": case.get("quality_run_id"),
        "target_findings": case.get("target_finding_ids", []),
        "classification": case.get("classification"),
        "diagnosis": {
            "verified_observations": diagnosis.get("observations", []),
            "probable_root_cause": diagnosis.get("probable_root_cause"),
            "ai_hypotheses": diagnosis.get("hypotheses", []),
            "inferences": diagnosis.get("inferences", []),
            "unknowns": diagnosis.get("unknowns", []),
            "environmental_factors": diagnosis.get("environmental_factors", []),
            "repairability": diagnosis.get("repairability"),
            "recommended_action": diagnosis.get("recommended_action"),
        },
        "proposal": proposal,
        "approvals": approvals,
        "attempt": attempt
        and {
            k: attempt.get(k)
            for k in (
                "id",
                "status",
                "repair_workspace_id",
                "apply_job_id",
                "repaired_revision_sha256",
                "verification_quality_run_id",
                "outcome",
                "evidence",
                "rollback",
            )
        },
        "verification": comparison
        and {
            "targets": comparison.get("targets"),
            "resolved": comparison.get("resolved"),
            "remaining": comparison.get("remaining"),
            "new_regressions": comparison.get("new"),
            "check_regressions": comparison.get("check_regressions"),
            "not_reverified": comparison.get("not_reverified"),
            "severity_changes": comparison.get("severity_changes"),
            "outcome_reasons": (attempt or {}).get("evidence", {}).get("outcome_reasons"),
        },
        "history": events,
        "limitations": limitations,
        "reproduction": {
            "base_revision_sha256": case["base_revision_sha256"],
            "proposal_sha256": (proposal or {}).get("proposal_sha256"),
            "patch_sha256": (proposal or {}).get("patch_sha256"),
            "repaired_revision_sha256": (attempt or {}).get("repaired_revision_sha256"),
            "verification_quality_run_id": (attempt or {}).get("verification_quality_run_id"),
            "how": "Apply the recorded patch to the base revision (hashes must match), then run Quality Guardian "
            "with the recorded profile on the resulting revision.",
        },
    }


def markdown(doc: dict[str, Any]) -> str:
    s, d = doc["summary"], doc["diagnosis"]
    lines = [
        f"# Recovery report ({doc['kind']})",
        "",
        f"**State: {s['state']}**; outcome: **{s.get('outcome') or 'none'}**",
        "",
        f"- Case `{s['case_id']}` ({s['origin']}), category `{s['category']}`, severity `{s['severity']}`",
        f"- Base revision `{doc['original_revision']['revision_sha256']}`",
        f"- Quality run `{doc.get('quality_run_id')}`; targets: " + ", ".join(f"`{t}`" for t in doc["target_findings"])
        or "-",
        "",
        "## Diagnosis",
        "",
        "### Verified observations",
    ]
    lines += [f"- {o['statement']} ({o['basis']})" for o in d["verified_observations"]] or ["- None."]
    rc = d.get("probable_root_cause") or {}
    lines += [
        "",
        f"### Probable root cause ({rc.get('basis')}, confidence {rc.get('confidence')})",
        f"{rc.get('statement')}",
        "",
        "### AI-generated hypotheses (unverified)",
    ]
    lines += [f"- [{h['confidence']}] {h['statement']}" for h in d["ai_hypotheses"]] or ["- None."]
    lines += ["", "### Unknowns"] + ([f"- {u}" for u in d["unknowns"]] or ["- None."])
    lines += ["", f"Repairability: `{d.get('repairability')}`; recommended action: `{d.get('recommended_action')}`"]
    p = doc.get("proposal")
    lines += ["", "## Repair proposal"]
    if p:
        lines += [
            f"- Revision {p['revision']}, generated by `{p['generated_by']}`, risk **{p['risk']}**",
            f"- Proposal sha256 `{p['proposal_sha256']}`; patch sha256 `{p['patch_sha256']}`",
            f"- Expected repaired revision `{p['expected_revision_sha256']}`",
            "",
            "| File | Op | Base | New |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| `{f['path']}` | {f['op']} | `{(f['base_sha256'] or '-')[:12]}` | `{(f['new_sha256'] or '-')[:12]}` |"
            for f in p["files"]
        ]
        lines += ["", "Risk reasons:"] + [f"- {r}" for r in p["risk_reasons"]]
    else:
        lines.append("- None.")
    lines += ["", "## Approvals"] + (
        [
            f"- {a['decision']} by `{a['decided_by']}` for `{a['proposal_sha256'][:16]}`"
            + (f" (invalidated: {a['invalidation_reason']})" if a.get("invalidated_at") else "")
            for a in doc["approvals"]
        ]
        or ["- None."]
    )
    a = doc.get("attempt")
    lines += ["", "## Application and verification"]
    if a:
        lines += [
            f"- Repair workspace `{a['repair_workspace_id']}`, sandbox job `{a['apply_job_id']}`",
            f"- Repaired revision `{a['repaired_revision_sha256']}`",
            f"- Verification quality run `{a['verification_quality_run_id']}`: outcome **{a['outcome']}**",
        ]
        v = doc.get("verification") or {}
        for key, title in (
            ("resolved", "Resolved"),
            ("remaining", "Remaining"),
            ("new_regressions", "New"),
            ("not_reverified", "Not re-verified"),
        ):
            items = v.get(key) or []
            lines.append(
                f"- {title}: {len(items)}"
                + ("".join(f"\n  - `{i['rule']}` {i.get('path')}:{i.get('line_start')}" for i in items[:20]))
            )
        lines += [f"- {r}" for r in (v.get("outcome_reasons") or [])]
        if a.get("rollback"):
            lines.append(f"- Rollback: {a['rollback']}")
    else:
        lines.append("- Not applied.")
    lines += ["", "## History"] + [
        f"- {e['created_at']}: {e.get('from_state')} → {e['to_state']} ({e['actor']}): {e['reason']}"
        for e in doc["history"]
    ]
    lines += ["", "## Limitations"] + ([f"- {x}" for x in doc["limitations"]] or ["- None recorded."])
    return "\n".join(lines) + "\n"
