"""
Diagnosis (Phase 8). A diagnosis keeps four things apart:

- observations: verified facts taken from Quality Guardian evidence (check
  statuses, tool messages, file/line locations), each with its evidence ids;
- hypotheses: model-generated explanations (Root-Cause Analyst), always
  labelled as hypotheses whatever confidence the model states;
- inferences: deterministic reasoning from observations;
- unknowns: what nobody established.

The probable root cause is a tool result only when a tool stated the defect
exactly (syntax error, lint rule, type error, formatting); otherwise it is a
hypothesis or unknown. Insufficient evidence routes the case to human review.
"""

from typing import Any

from .contracts import NOT_SOURCE_REPAIRABLE

#: Categories where the tool's own message is the root cause (no model needed to establish it).
TOOL_STATED = frozenset({"SYNTAX_ERROR", "LINT_ERROR", "TYPE_ERROR", "FORMATTING_ERROR"})
NON_REPAIR_ACTIONS = {
    "ENVIRONMENT_FAILURE": "fix_environment",
    "SANDBOX_FAILURE": "restore_sandbox",
    "RESOURCE_LIMIT": "review_limits",
    "SECRET_EXPOSURE": "revoke_and_rotate_secret",
    "DEPENDENCY_ISSUE": "deliberate_dependency_upgrade",
    "UNKNOWN": "human_investigation",
}


def deterministic(classification: dict[str, Any], context: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    cat = classification["category"]
    targets = context["targets"]
    observations = []
    for t in targets:
        loc = f"{t['path']}:{t['line_start']}" if t.get("path") and t.get("line_start") else (t.get("path") or "-")
        observations.append(
            {
                "statement": f"{t['check_id']} reported {t['rule']} at {loc}: {t['title']}",
                "evidence": {
                    "finding_id": t["id"],
                    "check_id": t["check_id"],
                    "evidence_ids": t.get("evidence_ids") or [],
                },
                "basis": t["kind"],
            }
        )
    for c in context["checks"]:
        observations.append(
            {
                "statement": f"check {c['check_id']} is {c['status']}"
                + (f" ({c['reason_code']})" if c.get("reason_code") else ""),
                "evidence": {"check_id": c["check_id"]},
                "basis": "check_status",
            }
        )
    locations = [{"path": t["path"], "line": t.get("line_start")} for t in targets if t.get("path")]
    inferences, unknowns = [], []
    if classification["environment_factors"]:
        inferences.append(
            "Some checks failed for environmental reasons; those are not evidence of a source "
            "defect: " + "; ".join(classification["environment_factors"][:5])
        )
    if cat in TOOL_STATED and targets and all(t["kind"] == "tool_result" and t.get("path") for t in targets):
        root = {"statement": "; ".join(t["title"] for t in targets[:5]), "basis": "tool_result", "confidence": "high"}
    elif targets:
        root = {
            "statement": "Not established: the evidence shows the failure, not its cause.",
            "basis": "unknown",
            "confidence": "low",
        }
        unknowns.append("Why the failure occurs (code defect, test defect or expectation change).")
    else:
        root = {
            "statement": "No Quality Guardian evidence identifies the defect.",
            "basis": "unknown",
            "confidence": "low",
        }
        unknowns.append("The defect has no verified location.")
    if cat in NOT_SOURCE_REPAIRABLE:
        repairability, action = "not_source_repairable", NON_REPAIR_ACTIONS.get(cat, "human_investigation")
    elif cat not in policy["supported_categories"]:
        repairability, action = "unsupported_category", "human_investigation"
    elif not locations and not context["excerpts"]:
        repairability, action = "insufficient_evidence", "human_investigation"
    else:
        repairability, action = "repairable", "propose_repair"
    return {
        "schema": "buildsphere.diagnosis/1",
        "category": cat,
        "classification_basis": classification["basis"],
        "observations": observations,
        "probable_root_cause": root,
        "supporting_evidence": [o["evidence"] for o in observations],
        "source_locations": locations,
        "related_dependencies": context.get("declared_dependencies", [])[:20] if cat == "TEST_COLLECTION_ERROR" else [],
        "alternatives": [],
        "environmental_factors": classification["environment_factors"],
        "hypotheses": [],
        "inferences": inferences,
        "unknowns": unknowns,
        "repairability": repairability,
        "recommended_action": action,
        "needs_hypotheses": repairability == "repairable" and root["basis"] != "tool_result",
    }


def merge_hypotheses(
    diagnosis: dict[str, Any], output: dict[str, Any] | None, *, agent_ref: str, execution_id: str | None
) -> dict[str, Any]:
    """Adds model hypotheses; they never replace verified observations or become 'confirmed'."""
    d = dict(diagnosis)
    if not output:
        d["unknowns"] = [*d["unknowns"], "No root-cause hypothesis is available (AI analysis did not complete)."]
        return d
    hyps = []
    for h in output.get("hypotheses", [])[:5]:
        hyps.append(
            {
                "statement": h["statement"],
                "confidence": h["confidence"],
                "evidence": h["evidence"],
                "basis": "hypothesis",
                "source": agent_ref,
                "execution_id": execution_id,
            }
        )
    d["hypotheses"] = hyps
    d["alternatives"] = [a for a in output.get("alternatives", [])][:5]
    d["unknowns"] = [*d["unknowns"], *output.get("unknowns", [])][:10]
    if hyps and d["probable_root_cause"]["basis"] == "unknown":
        top = max(hyps, key=lambda h: {"high": 2, "medium": 1, "low": 0}[h["confidence"]])
        d["probable_root_cause"] = {
            "statement": top["statement"],
            "basis": "hypothesis",
            "confidence": top["confidence"],
            "source": agent_ref,
        }
    if output.get("insufficient_evidence"):
        d["repairability"], d["recommended_action"] = "insufficient_evidence", "human_investigation"
    return d
