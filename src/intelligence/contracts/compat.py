"""Version negotiation for consumers of the project specification contract."""

from collections.abc import Mapping
from typing import Any

from .v1 import SCHEMA_VERSION, SPECIFICATION_CONTRACT, ProjectSpecification


class IncompatibleContractError(ValueError):
    """The payload is not a project specification this code can read."""


def supported_major() -> int:
    return int(SCHEMA_VERSION.split(".")[0])


def parse_project_specification(payload: Mapping[str, Any]) -> ProjectSpecification:
    """
    Parses a serialized specification after checking the contract name and
    MAJOR schema version. Newer MINOR versions are accepted (unknown fields
    are ignored); a different MAJOR is rejected before any field is read.
    """
    if not isinstance(payload, Mapping):
        raise IncompatibleContractError("specification payload must be a JSON object")
    if payload.get("contract") != SPECIFICATION_CONTRACT:
        raise IncompatibleContractError(f"not a {SPECIFICATION_CONTRACT} payload")
    version = str(payload.get("schema_version", ""))
    major, _, minor = version.partition(".")
    if not (major.isdigit() and minor.isdigit()):
        raise IncompatibleContractError(f"malformed schema_version {version!r}")
    if int(major) != supported_major():
        raise IncompatibleContractError(
            f"unsupported schema_version {version}; this consumer supports {supported_major()}.x"
        )
    return ProjectSpecification.model_validate(dict(payload))
