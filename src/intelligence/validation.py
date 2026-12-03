"""
Readiness validation of a project specification for Boom planning.

Errors make a specification `invalid` (not ready for planning); warnings are
reported but don't block. Staleness is detected through each artifact's
`based_on` record: an artifact derived from an older requirements version
than the current one is stale.
"""

from dataclasses import dataclass, field

from .contracts.v1 import (
    ArchitectureSpec,
    ClarificationRecord,
    FeasibilityReport,
    RequirementSet,
    SpecificationValidation,
    TechnologyStack,
    ValidationIssue,
)

DERIVED_KINDS = ("srs", "feasibility", "technology", "architecture")


@dataclass(frozen=True)
class ArtifactInfo:
    version: int
    based_on: dict[str, int] = field(default_factory=dict)


def validate_specification(
    *,
    requirements: RequirementSet | None,
    requirements_version: int | None,
    artifacts: dict[str, ArtifactInfo | None],
    feasibility: FeasibilityReport | None,
    technology: TechnologyStack | None,
    architecture: ArchitectureSpec | None,
    clarifications: list[ClarificationRecord],
) -> SpecificationValidation:
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    if requirements is None:
        errors.append(
            ValidationIssue(
                code="MISSING_REQUIREMENTS", message="No requirement set has been generated.", path="requirements"
            )
        )
    for kind in DERIVED_KINDS:
        info = artifacts.get(kind)
        if info is None:
            errors.append(
                ValidationIssue(code=f"MISSING_{kind.upper()}", message=f"No {kind} artifact exists.", path=kind)
            )
        elif requirements_version is not None and info.based_on.get("requirements") != requirements_version:
            errors.append(
                ValidationIssue(
                    code=f"STALE_{kind.upper()}",
                    path=kind,
                    message=f"{kind} v{info.version} was derived from requirements "
                    f"v{info.based_on.get('requirements')}, but the current requirements are v{requirements_version}.",
                )
            )

    arch_info, tech_info = artifacts.get("architecture"), artifacts.get("technology")
    if arch_info and tech_info and arch_info.based_on.get("technology") not in (None, tech_info.version):
        warnings.append(
            ValidationIssue(
                code="STALE_ARCHITECTURE_STACK",
                path="architecture",
                message=(
                    f"architecture used technology v{arch_info.based_on.get('technology')}; "
                    f"current is v{tech_info.version}."
                ),
            )
        )

    if requirements is not None:
        known = requirements.requirement_ids()
        for kind, doc in (("feasibility", feasibility), ("technology", technology), ("architecture", architecture)):
            if doc is None:
                continue
            unknown = sorted(doc.referenced_requirement_ids() - known)
            if unknown:
                errors.append(
                    ValidationIssue(
                        code="UNKNOWN_REQUIREMENT_REFERENCE",
                        path=kind,
                        message=f"{kind} references requirements not in the current set: {', '.join(unknown)}",
                    )
                )

        unconfirmed = [r.id for r in requirements.requirements if r.priority == "must" and r.origin != "explicit"]
        if unconfirmed:
            warnings.append(
                ValidationIssue(
                    code="UNCONFIRMED_MUST_REQUIREMENTS",
                    path="requirements",
                    message=(
                        "'must' requirements not stated by the user (inferred or recommended): "
                        + ", ".join(unconfirmed)
                    ),
                )
            )
        if architecture is not None:
            covered = architecture.referenced_requirement_ids()
            uncovered = [r.id for r in requirements.requirements if r.type == "functional" and r.id not in covered]
            if uncovered:
                warnings.append(
                    ValidationIssue(
                        code="UNCOVERED_REQUIREMENTS",
                        path="architecture",
                        message=f"functional requirements not assigned to any component: {', '.join(uncovered)}",
                    )
                )

    for q in clarifications:
        if q.status != "open":
            continue
        if q.blocks_architecture:
            errors.append(
                ValidationIssue(
                    code="BLOCKING_QUESTION_OPEN",
                    path=f"clarifications.{q.id}",
                    message=f"{q.id} must be answered or dismissed: {q.question}",
                )
            )
        else:
            warnings.append(ValidationIssue(code="OPEN_QUESTION", path=f"clarifications.{q.id}", message=q.question))

    if feasibility is not None:
        if feasibility.overall_assessment == "not_feasible":
            errors.append(ValidationIssue(code="NOT_FEASIBLE", path="feasibility", message=feasibility.summary))
        elif feasibility.overall_assessment == "insufficient_information":
            warnings.append(
                ValidationIssue(
                    code="FEASIBILITY_INSUFFICIENT_INFORMATION",
                    path="feasibility",
                    message="Feasibility could not be concluded from the available information.",
                )
            )

    status = "invalid" if errors else ("valid_with_warnings" if warnings else "valid")
    return SpecificationValidation(status=status, ready_for_planning=not errors, errors=errors, warnings=warnings)
