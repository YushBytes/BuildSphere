"""
Boom's side of the Intelligence -> Boom contract.

Boom depends only on the public contract package (src.intelligence.contracts):
the specification model, the content-level readiness checks, canonical
hashing and the SnapshotSource port. It never imports Intelligence
services, prompts or persistence.

`accept_snapshot()` is the single entry point through which a specification
enters orchestration. It trusts nothing embedded in the snapshot — in
particular not `validation.ready_for_planning` — and re-verifies:

1. the snapshot exists for the expected project and version;
2. its canonicalization is supported and its stored content matches its hash;
3. the contract name and MAJOR schema version are supported;
4. project and organization identifiers match the caller's project;
5. content-level readiness (required sections, consistent artifact versions,
   references, blockers, feasibility) via contracts.readiness;
6. an *approved* decision exists, bound to this snapshot id and hash;
7. the project has not changed since the snapshot (no stale input).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.intelligence.contracts import (
    CANONICALIZATION,
    IncompatibleContractError,
    ProjectSpecification,
    SnapshotRecord,
    SnapshotSource,
    check_specification,
    parse_project_specification,
    sha256_hex,
)


class SpecificationRejected(ValueError):
    """The snapshot cannot be used for planning. `code` is a stable machine-readable reason."""

    def __init__(self, code: str, message: str, details: list[str] | None = None):
        self.code = code
        self.details = details or []
        super().__init__(message)


@dataclass(frozen=True)
class AcceptedSpecification:
    snapshot: SnapshotRecord
    specification: ProjectSpecification
    approval_id: str


def _parse(content: Mapping[str, Any]) -> ProjectSpecification:
    try:
        return parse_project_specification(content)
    except IncompatibleContractError as exc:
        raise SpecificationRejected("UNSUPPORTED_CONTRACT", str(exc)) from None
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        raise SpecificationRejected(
            "INVALID_SPECIFICATION", "The snapshot does not match the contract schema.", [str(exc)[:500]]
        ) from None


def accept_snapshot(
    source: SnapshotSource, *, project_id: str, organization_id: str, version: int
) -> AcceptedSpecification:
    record = source.get_snapshot(project_id, version)
    if record is None:
        raise SpecificationRejected("SNAPSHOT_NOT_FOUND", f"Specification snapshot v{version} does not exist.")
    if record.project_id != project_id or record.organization_id != organization_id:
        raise SpecificationRejected("PROJECT_MISMATCH", "The snapshot belongs to a different project.")
    if record.canonicalization != CANONICALIZATION:
        raise SpecificationRejected(
            "UNSUPPORTED_CANONICALIZATION", f"Canonicalization {record.canonicalization!r} is not supported."
        )
    if sha256_hex(record.content) != record.content_sha256:
        raise SpecificationRejected("HASH_MISMATCH", "The snapshot content does not match its stored hash.")

    spec = _parse(record.content)
    if spec.project.project_id != project_id or spec.project.organization_id != organization_id:
        raise SpecificationRejected("PROJECT_MISMATCH", "The snapshot content references a different project.")
    if spec.specification_version != version:
        raise SpecificationRejected("VERSION_MISMATCH", "The snapshot content declares a different version.")

    errors, _warnings = check_specification(spec)
    if errors:
        raise SpecificationRejected(
            "NOT_READY", "The specification is not ready for planning.", [f"{e.code}: {e.message}" for e in errors]
        )

    approval = source.get_approval(record.snapshot_id)
    if approval is None or approval.decision != "approved":
        raise SpecificationRejected("NOT_APPROVED", "The snapshot has not been approved.")
    if approval.snapshot_id != record.snapshot_id or approval.content_sha256 != record.content_sha256:
        raise SpecificationRejected("APPROVAL_MISMATCH", "The approval was given for a different snapshot.")

    if not source.is_current(record):
        raise SpecificationRejected("STALE_SNAPSHOT", "The project changed after this snapshot was taken.")
    return AcceptedSpecification(snapshot=record, specification=spec, approval_id=approval.approval_id)


__all__ = ["AcceptedSpecification", "SpecificationRejected", "accept_snapshot"]
