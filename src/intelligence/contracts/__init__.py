"""
Public, versioned Intelligence contracts. Boom Engine (and any other
consumer) imports from here — never from Intelligence services, persistence,
or prompts.
"""

from .canonical import CANONICALIZATION, canonical_bytes, sha256_hex
from .compat import IncompatibleContractError, parse_project_specification, supported_major
from .readiness import check_specification
from .snapshots import ApprovalRecord, SnapshotRecord, SnapshotSource
from .v1 import *  # noqa: F401,F403
from .v1 import SCHEMA_VERSION, SPECIFICATION_CONTRACT, ProjectSpecification

__all__ = [
    "SCHEMA_VERSION",
    "SPECIFICATION_CONTRACT",
    "CANONICALIZATION",
    "ProjectSpecification",
    "IncompatibleContractError",
    "parse_project_specification",
    "supported_major",
    "check_specification",
    "canonical_bytes",
    "sha256_hex",
    "SnapshotRecord",
    "ApprovalRecord",
    "SnapshotSource",
]
