"""
Readiness of the CURRENT project state for snapshotting and approval.

Combines two independent sources of errors:
- freshness of each artifact against the latest idea revision,
  clarification revision and upstream artifact versions (freshness.py);
- content-level checks of the assembled specification
  (contracts/readiness.py — the same checks Boom re-runs on snapshots).
Readiness is derived from persisted data only; no model output can set it.
"""

from .contracts.readiness import check_specification
from .contracts.v1 import ProjectSpecification, SpecificationValidation, ValidationIssue
from .freshness import Freshness

_REASON_TEXT = {
    "IDEA_REVISED": "the idea was revised after they were generated",
    "CLARIFICATIONS_RESOLVED": "a clarification was answered or resolved after they were generated",
    "REQUIREMENTS_CHANGED": "they were derived from an older requirements version",
    "REQUIREMENTS_STALE": "the requirements they were derived from are stale",
    "TECHNOLOGY_CHANGED": "a newer technology stack exists",
}


def freshness_issues(freshness: dict[str, Freshness | None]) -> list[ValidationIssue]:
    issues = []
    for kind, state in freshness.items():
        if state is not None and not state.fresh:
            why = "; ".join(_REASON_TEXT.get(r, r) for r in state.reasons)
            issues.append(
                ValidationIssue(
                    code=f"STALE_{kind.upper()}", path=kind, message=f"{kind} v{state.version} is stale: {why}."
                )
            )
    return issues


def validate(spec: ProjectSpecification, freshness: dict[str, Freshness | None]) -> SpecificationValidation:
    content_errors, warnings = check_specification(spec)
    errors = freshness_issues(freshness) + content_errors
    status = "invalid" if errors else ("valid_with_warnings" if warnings else "valid")
    return SpecificationValidation(status=status, ready_for_planning=not errors, errors=errors, warnings=warnings)
