"""
Content-level readiness checks for a ProjectSpecification.

Pure functions over the contract only (no database, no Intelligence
internals), so any consumer — Boom in particular — can re-verify a stored
snapshot independently instead of trusting its embedded `validation`.

Errors block planning; warnings do not.
"""

from .v1 import ProjectSpecification, ValidationIssue

REQUIRED_ARTIFACT_KINDS = ("requirements", "srs", "feasibility", "technology", "architecture")
DERIVED_KINDS = ("srs", "feasibility", "technology", "architecture")


def _issue(code: str, message: str, path: str | None = None) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, path=path)


def check_specification(spec: ProjectSpecification) -> tuple[list[ValidationIssue], list[ValidationIssue]]:
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    # Required sections.
    if spec.requirements is None or not spec.requirements.requirements:
        errors.append(_issue("MISSING_REQUIREMENTS", "The specification has no requirements.", "requirements"))
    for kind, value in (
        ("feasibility", spec.feasibility),
        ("technology", spec.technology),
        ("architecture", spec.architecture),
    ):
        if value is None:
            errors.append(_issue(f"MISSING_{kind.upper()}", f"The specification has no {kind}.", kind))

    # Artifact references: each required kind exactly once, versions mutually consistent.
    refs: dict[str, list] = {}
    for ref in spec.artifacts:
        refs.setdefault(ref.kind, []).append(ref)
    for kind in REQUIRED_ARTIFACT_KINDS:
        found = refs.get(kind, [])
        if len(found) != 1:
            errors.append(
                _issue(
                    f"MISSING_{kind.upper()}" if not found else "DUPLICATE_ARTIFACT_REFERENCE",
                    f"Expected exactly one {kind} artifact reference, found {len(found)}.",
                    "artifacts",
                )
            )
    req_ref = refs.get("requirements", [None])[0]
    if req_ref is not None:
        for kind in DERIVED_KINDS:
            for ref in refs.get(kind, []):
                if ref.based_on.get("requirements") != req_ref.version:
                    errors.append(
                        _issue(
                            "INCONSISTENT_ARTIFACT_VERSIONS",
                            f"{kind} v{ref.version} was derived from requirements v{ref.based_on.get('requirements')}, "
                            f"not v{req_ref.version}.",
                            "artifacts",
                        )
                    )
        if req_ref.based_on.get("idea") != spec.source.revision:
            errors.append(
                _issue(
                    "INCONSISTENT_SOURCE_REVISION",
                    f"requirements were derived from idea revision {req_ref.based_on.get('idea')}, "
                    f"but the specification's source is revision {spec.source.revision}.",
                    "source",
                )
            )
        if (
            spec.source.clarification_revision is not None
            and req_ref.based_on.get("clarifications", 0) != spec.source.clarification_revision
        ):
            errors.append(
                _issue(
                    "INCONSISTENT_CLARIFICATION_REVISION",
                    "requirements do not incorporate every recorded clarification resolution.",
                    "source",
                )
            )
    tech_refs, arch_refs = refs.get("technology", []), refs.get("architecture", [])
    if len(tech_refs) == 1 and len(arch_refs) == 1 and arch_refs[0].based_on.get("technology") != tech_refs[0].version:
        errors.append(
            _issue(
                "INCONSISTENT_ARTIFACT_VERSIONS",
                f"architecture was not designed with technology v{tech_refs[0].version}.",
                "artifacts",
            )
        )

    # References into the requirement set.
    if spec.requirements is not None:
        known = spec.requirements.requirement_ids()
        for kind, doc in (
            ("feasibility", spec.feasibility),
            ("technology", spec.technology),
            ("architecture", spec.architecture),
        ):
            if doc is None:
                continue
            unknown = sorted(doc.referenced_requirement_ids() - known)
            if unknown:
                errors.append(
                    _issue(
                        "UNKNOWN_REQUIREMENT_REFERENCE",
                        f"{kind} references requirements not in the set: {', '.join(unknown)}",
                        kind,
                    )
                )
        unconfirmed = [r.id for r in spec.requirements.requirements if r.priority == "must" and r.origin != "explicit"]
        if unconfirmed:
            warnings.append(
                _issue(
                    "UNCONFIRMED_MUST_REQUIREMENTS",
                    "'must' requirements not stated by the user: " + ", ".join(unconfirmed),
                    "requirements",
                )
            )
        if spec.architecture is not None:
            covered = spec.architecture.referenced_requirement_ids()
            uncovered = [r.id for r in spec.requirements.requirements if r.type == "functional" and r.id not in covered]
            if uncovered:
                warnings.append(
                    _issue(
                        "UNCOVERED_REQUIREMENTS",
                        "functional requirements not assigned to any component: " + ", ".join(uncovered),
                        "architecture",
                    )
                )

    # Clarifications.
    for q in spec.clarifications:
        if q.status == "open" and q.blocks_architecture:
            errors.append(
                _issue(
                    "BLOCKING_QUESTION_OPEN",
                    f"{q.id} must be answered or resolved: {q.question}",
                    f"clarifications.{q.id}",
                )
            )
        elif q.status == "open":
            warnings.append(_issue("OPEN_QUESTION", q.question, f"clarifications.{q.id}"))
        elif q.status == "dismissed" and q.blocks_architecture and not q.assumption:
            errors.append(
                _issue(
                    "BLOCKING_QUESTION_UNRESOLVED",
                    f"{q.id} was dismissed without a recorded assumption.",
                    f"clarifications.{q.id}",
                )
            )

    # Feasibility verdict.
    if spec.feasibility is not None:
        if spec.feasibility.overall_assessment == "not_feasible":
            errors.append(_issue("NOT_FEASIBLE", spec.feasibility.summary, "feasibility"))
        elif spec.feasibility.overall_assessment == "insufficient_information":
            warnings.append(
                _issue(
                    "FEASIBILITY_INSUFFICIENT_INFORMATION",
                    "Feasibility could not be concluded from the available information.",
                    "feasibility",
                )
            )
    return errors, warnings
