"""
Public, versioned Intelligence contracts. Boom Engine (and any other
consumer) imports from here — never from Intelligence services, persistence,
or prompts.
"""

from .compat import IncompatibleContractError, parse_project_specification, supported_major
from .v1 import *  # noqa: F401,F403
from .v1 import SCHEMA_VERSION, SPECIFICATION_CONTRACT, ProjectSpecification

__all__ = [
    "SCHEMA_VERSION",
    "SPECIFICATION_CONTRACT",
    "ProjectSpecification",
    "IncompatibleContractError",
    "parse_project_specification",
    "supported_major",
]
