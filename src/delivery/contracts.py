"""
Delivery Platform contracts (Phase 9, ADR-018): the delivery case state machine,
errors and request models.

BuildSphere never delivers unverified or unauthorized changes: a case is bound
to one Quality Guardian run whose gate passed, and every repository write and
deployment needs an exact, recorded authorization.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DELIVERY_VERSION = "dl-1.0"
SCHEMA_CHANGESET = "buildsphere.changeset/1"
SCHEMA_REPORT = "buildsphere.delivery-report/1"
COMMIT_TRAILER = "BuildSphere-Delivery"

STATES = (
    "CREATED",
    "VALIDATING",
    "READY",
    "AWAITING_APPROVAL",
    "APPROVED",
    "PREPARING",
    "REPOSITORY_UPDATED",
    "COMMITTED",
    "PUSHED",
    "RELEASE_PREPARED",
    "BUILDING",
    "ARTIFACT_READY",
    "DEPLOYING",
    "DEPLOYED",
    "VERIFYING",
    "SUCCEEDED",
    "FAILED",
    "REJECTED",
    "ROLLING_BACK",
    "ROLLED_BACK",
    "CANCELLED",
    "NEEDS_HUMAN_REVIEW",
)
_ANY_CANCEL = {"CANCELLED"}
TRANSITIONS: dict[str, frozenset[str]] = {
    k: frozenset(v)
    for k, v in {
        "CREATED": {"VALIDATING", "FAILED", *_ANY_CANCEL},
        "VALIDATING": {"READY", "REJECTED", "NEEDS_HUMAN_REVIEW", "FAILED", *_ANY_CANCEL},
        "READY": {"AWAITING_APPROVAL", "VALIDATING", *_ANY_CANCEL},
        # AWAITING_APPROVAL / APPROVED serve two stages (repository, deployment); `case.stage` says which.
        "AWAITING_APPROVAL": {"APPROVED", "REJECTED", "VALIDATING", *_ANY_CANCEL},
        "APPROVED": {"PREPARING", "DEPLOYING", "FAILED", "VALIDATING", *_ANY_CANCEL},
        "PREPARING": {"REPOSITORY_UPDATED", "FAILED", "NEEDS_HUMAN_REVIEW", *_ANY_CANCEL},
        "REPOSITORY_UPDATED": {"COMMITTED", "FAILED", "NEEDS_HUMAN_REVIEW", *_ANY_CANCEL},
        "COMMITTED": {"PUSHED", "FAILED", "NEEDS_HUMAN_REVIEW", *_ANY_CANCEL},
        "PUSHED": {"RELEASE_PREPARED", *_ANY_CANCEL},
        "RELEASE_PREPARED": {"BUILDING", "PUSHED", *_ANY_CANCEL},
        "BUILDING": {"ARTIFACT_READY", "FAILED", *_ANY_CANCEL},
        "ARTIFACT_READY": {"AWAITING_APPROVAL", "DEPLOYING", "RELEASE_PREPARED", *_ANY_CANCEL},
        "DEPLOYING": {"DEPLOYED", "FAILED", "NEEDS_HUMAN_REVIEW", *_ANY_CANCEL},
        "DEPLOYED": {"VERIFYING", "FAILED", *_ANY_CANCEL},
        "VERIFYING": {"SUCCEEDED", "FAILED", "NEEDS_HUMAN_REVIEW", *_ANY_CANCEL},
        "SUCCEEDED": {"AWAITING_APPROVAL", "DEPLOYING", "ROLLING_BACK"},
        "FAILED": {"ROLLING_BACK", *_ANY_CANCEL},
        "NEEDS_HUMAN_REVIEW": {"VALIDATING", "ROLLING_BACK", "REJECTED", *_ANY_CANCEL},
        "ROLLING_BACK": {"ROLLED_BACK", "FAILED", "NEEDS_HUMAN_REVIEW"},
        "ROLLED_BACK": {"AWAITING_APPROVAL", "DEPLOYING", *_ANY_CANCEL},
        # A rejected deployment plan leaves the verified artifact deployable again (stage "deployment").
        "REJECTED": {"VALIDATING", "AWAITING_APPROVAL", "DEPLOYING", *_ANY_CANCEL},
        "CANCELLED": set(),
    }.items()
}
HALTED = frozenset({"FAILED", "REJECTED", "CANCELLED", "NEEDS_HUMAN_REVIEW", "ROLLED_BACK"})


class IllegalTransition(ValueError):
    pass


def check_transition(current: str, target: str) -> None:
    if target not in TRANSITIONS.get(current, frozenset()):
        raise IllegalTransition(f"delivery case: {current} -> {target} is not allowed")


class DeliveryError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details or {}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaseCreate(_Strict):
    quality_run_id: str = Field(min_length=1, max_length=36)
    recovery_case_id: str | None = Field(default=None, min_length=1, max_length=36)
    repository_id: str = Field(min_length=1, max_length=36)
    branch: str | None = Field(default=None, min_length=1, max_length=200)  # default: buildsphere/delivery-<id>
    branch_mode: Literal["new", "existing"] = "new"
    commit_message: str | None = Field(default=None, min_length=5, max_length=2000)
    gate_waiver_reason: str | None = Field(default=None, min_length=20, max_length=2000)


class RepositoryCreate(_Strict):
    provider: Literal["github", "fake"]
    owner: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._-]{1,100}$")
    credential_ref: str | None = Field(default=None, max_length=200)  # a reference, never a token
    seed_snapshot_id: str | None = Field(default=None, max_length=36)  # fake provider only (development/tests)


class TargetCreate(_Strict):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    provider: Literal["fake"]
    config: dict[str, Any] = Field(default_factory=dict)  # non-secret provider configuration
    allowed_hosts: list[str] = Field(default_factory=list, max_length=20)
    health_url: str | None = Field(default=None, max_length=500)


class EnvironmentCreate(_Strict):
    name: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    kind: Literal["development", "staging", "production"]
    target_id: str = Field(min_length=1, max_length=36)
    config_ref: str | None = Field(default=None, max_length=200)
    requires_approval: bool = True
    deployers: Literal["admins", "members"] = "admins"
    rollback: Literal["manual", "automatic_on_failed_health"] = "manual"


class SecretRefCreate(_Strict):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[A-Z][A-Z0-9_]{0,79}$")
    environment_id: str = Field(min_length=1, max_length=36)
    purpose: Literal["deployment"] = "deployment"
    # managed: a platform secret (secret:<id>, Phase 12); dev_env: development only; vault: a declaration that
    # never resolves (use managed secrets backed by the configured store instead).
    provider: Literal["managed", "dev_env", "vault"]
    locator: str = Field(
        min_length=1, max_length=200
    )  # e.g. secret:<id> or env:BUILDSPHERE_DEV_SECRET_X - never a value


class ReleaseCreate(_Strict):
    version: str | None = Field(default=None, min_length=1, max_length=64)  # only for version_policy=explicit
    notes: str | None = Field(default=None, max_length=20_000)


class DeploymentCreate(_Strict):
    release_id: str = Field(min_length=1, max_length=36)
    environment_id: str = Field(min_length=1, max_length=36)
