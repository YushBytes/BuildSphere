"""
Versioned delivery policies (Phase 9). Tenant/project scoped (delivery_policies),
audited; the effective document is recorded on every case.

Fixed rules no policy can relax: never force push, never rewrite history,
production deployments always need an explicit admin approval, quality gate
waivers need an admin, a reason and an audit record and only when the policy
explicitly allows them, an agent can never authorize anything.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

POLICY_SCHEMA = "buildsphere.delivery-policy/1"
PROFILE_RANK = {"quick": 0, "standard": 1, "comprehensive": 2}


def _default_branches() -> list[str]:
    return ["buildsphere/*"]


class DeliveryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_: Literal["buildsphere.delivery-policy/1"] = Field(default="buildsphere.delivery-policy/1", alias="schema")
    version: str = Field(default="default-1", min_length=1, max_length=40)
    allowed_repositories: list[str] = Field(default_factory=list, max_length=50)  # "owner/name"; empty: none allowed
    allowed_branches: list[str] = Field(default_factory=_default_branches, max_length=50)  # glob patterns
    allow_default_branch: bool = False  # direct pushes to the default branch need explicit permission
    allow_existing_branch: bool = True  # fast-forward an existing authorized branch
    required_quality_profile: Literal["quick", "standard", "comprehensive"] = "standard"
    allow_gate_waiver: bool = False
    require_verified_recovery: bool = True
    allow_deletions: bool = False
    allow_binary: Literal[False] = False  # binary transfer is not supported
    max_files: int = Field(default=200, ge=1, le=5000)
    max_change_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024)
    allowed_targets: list[str] = Field(default_factory=list, max_length=50)  # target names; empty: none
    allowed_environments: list[str] = Field(default_factory=list, max_length=50)
    build_limits: dict[str, int] = Field(default_factory=lambda: {"wall_clock_seconds": 600, "memory_mib": 1024})
    deployment_timeout_seconds: int = Field(default=600, ge=10, le=3600)
    version_policy: Literal["commit", "date", "explicit"] = "commit"
    explicit_version_pattern: str = Field(default=r"^v?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$", max_length=200)

    def view(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


DEFAULT_POLICY = DeliveryPolicy()


def parse(document: dict[str, Any] | None) -> DeliveryPolicy:
    return DeliveryPolicy.model_validate(document) if document else DEFAULT_POLICY
