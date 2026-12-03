"""
Boom's side of the Intelligence -> Boom contract.

Boom depends only on the public, versioned contract package
(src.intelligence.contracts) — never on Intelligence services, prompts or
persistence. This module is the single entry point through which a project
specification snapshot will enter orchestration. Turning an accepted
specification into an execution plan is roadmap Phase 3 and is deliberately
not implemented here.
"""

from collections.abc import Mapping
from typing import Any

from src.intelligence.contracts import IncompatibleContractError, ProjectSpecification, parse_project_specification


class SpecificationNotReady(ValueError):
    """The specification parsed, but its validation says it is not ready for planning."""


def accept_specification(payload: Mapping[str, Any], *, expected_project_id: str | None = None) -> ProjectSpecification:
    """
    Validates a serialized specification for planning:
    contract name and MAJOR version (IncompatibleContractError), schema
    (pydantic ValidationError), project ownership, and readiness
    (SpecificationNotReady when validation reports errors).
    """
    spec = parse_project_specification(payload)
    if expected_project_id is not None and spec.project.project_id != expected_project_id:
        raise IncompatibleContractError("specification belongs to a different project")
    if not spec.validation.ready_for_planning:
        codes = ", ".join(sorted({e.code for e in spec.validation.errors})) or "unknown"
        raise SpecificationNotReady(f"specification is not ready for planning ({codes})")
    return spec


__all__ = ["accept_specification", "SpecificationNotReady", "IncompatibleContractError"]
