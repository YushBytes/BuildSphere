"""
Recovery Engine contracts (Phase 8, ADR-017): the case state machine, failure
categories, risk levels and verification outcomes.

A repair is successful only when it was authorized for an exact proposal,
applied in the Assembly Sandbox, and independently verified by Quality
Guardian. Nothing in this vocabulary lets an AI output stand in for that.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RECOVERY_VERSION = "re-1.0"
SCHEMA_PROPOSAL = "buildsphere.repair-proposal/1"
SCHEMA_PATCH = "buildsphere.patch/1"
SCHEMA_REPORT = "buildsphere.recovery-report/1"

# ── case state machine ───────────────────────────────────────────────────────

STATES = (
    "CREATED",
    "ANALYZING",
    "DIAGNOSED",
    "PROPOSAL_READY",
    "AWAITING_APPROVAL",
    "APPROVED",
    "APPLYING",
    "APPLIED",
    "VERIFYING",
    "VERIFIED",
    "FAILED",
    "REJECTED",
    "ROLLED_BACK",
    "CANCELLED",
    "NEEDS_HUMAN_REVIEW",
)
TERMINAL = frozenset({"CANCELLED"})
#: States in which no workflow step may make progress (steps observe them and stop).
HALTED = frozenset({"FAILED", "REJECTED", "ROLLED_BACK", "CANCELLED", "NEEDS_HUMAN_REVIEW", "VERIFIED"})
TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"ANALYZING", "CANCELLED", "FAILED"}),
    "ANALYZING": frozenset({"DIAGNOSED", "PROPOSAL_READY", "NEEDS_HUMAN_REVIEW", "REJECTED", "FAILED", "CANCELLED"}),
    "DIAGNOSED": frozenset({"ANALYZING", "PROPOSAL_READY", "NEEDS_HUMAN_REVIEW", "REJECTED", "FAILED", "CANCELLED"}),
    "PROPOSAL_READY": frozenset({"AWAITING_APPROVAL", "ANALYZING", "REJECTED", "CANCELLED"}),
    "AWAITING_APPROVAL": frozenset({"APPROVED", "REJECTED", "ANALYZING", "CANCELLED"}),
    "APPROVED": frozenset({"APPLYING", "ANALYZING", "FAILED", "CANCELLED"}),
    "APPLYING": frozenset({"APPLIED", "FAILED", "CANCELLED"}),
    "APPLIED": frozenset({"VERIFYING", "FAILED", "CANCELLED", "ROLLED_BACK"}),
    "VERIFYING": frozenset({"VERIFIED", "FAILED", "NEEDS_HUMAN_REVIEW", "CANCELLED"}),
    "VERIFIED": frozenset({"ROLLED_BACK"}),
    "FAILED": frozenset({"ROLLED_BACK", "ANALYZING", "CANCELLED"}),
    "REJECTED": frozenset({"ANALYZING", "CANCELLED"}),
    "ROLLED_BACK": frozenset({"ANALYZING", "CANCELLED"}),
    "NEEDS_HUMAN_REVIEW": frozenset({"ANALYZING", "REJECTED", "ROLLED_BACK", "CANCELLED"}),
    "CANCELLED": frozenset(),
}


class IllegalTransition(ValueError):
    pass


def check_transition(current: str, target: str) -> None:
    if target not in TRANSITIONS.get(current, frozenset()):
        raise IllegalTransition(f"recovery case: {current} -> {target} is not allowed")


# ── failure categories ───────────────────────────────────────────────────────

CATEGORIES = (
    "SYNTAX_ERROR",
    "TEST_FAILURE",
    "TEST_COLLECTION_ERROR",
    "BUILD_FAILURE",
    "TYPE_ERROR",
    "LINT_ERROR",
    "FORMATTING_ERROR",
    "DEPENDENCY_ISSUE",
    "SECURITY_FINDING",
    "SECRET_EXPOSURE",
    "API_CONTRACT_VIOLATION",
    "MIGRATION_FAILURE",
    "ARCHITECTURE_VIOLATION",
    "RESOURCE_LIMIT",
    "SANDBOX_FAILURE",
    "ENVIRONMENT_FAILURE",
    "UNKNOWN",
)
#: Never repaired with a source patch: the evidence points outside the source (or a patch cannot help).
NOT_SOURCE_REPAIRABLE = frozenset(
    {"ENVIRONMENT_FAILURE", "SANDBOX_FAILURE", "RESOURCE_LIMIT", "SECRET_EXPOSURE", "DEPENDENCY_ISSUE"}
)

# ── risk ─────────────────────────────────────────────────────────────────────

RISK_LEVELS = ("LOW", "MEDIUM", "HIGH", "PROHIBITED")
RISK_RANK = {r: i for i, r in enumerate(RISK_LEVELS)}

# ── verification ─────────────────────────────────────────────────────────────

OUTCOMES = ("VERIFIED", "PARTIALLY_VERIFIED", "FAILED_VERIFICATION", "INCOMPLETE_VERIFICATION", "NEEDS_HUMAN_REVIEW")
OUTCOME_TO_STATE = {
    "VERIFIED": "VERIFIED",
    "PARTIALLY_VERIFIED": "NEEDS_HUMAN_REVIEW",
    "FAILED_VERIFICATION": "FAILED",
    "INCOMPLETE_VERIFICATION": "NEEDS_HUMAN_REVIEW",
    "NEEDS_HUMAN_REVIEW": "NEEDS_HUMAN_REVIEW",
}


class RecoveryError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ── requests ─────────────────────────────────────────────────────────────────


class CaseFromQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quality_run_id: str = Field(min_length=1, max_length=36)
    finding_ids: list[str] = Field(default_factory=list, max_length=20)
    check_ids: list[str] = Field(default_factory=list, max_length=10)  # check-level failures without findings
    description: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _targets(self) -> "CaseFromQuality":
        if not self.finding_ids and not self.check_ids:
            raise ValueError("name at least one finding_id or check_id")
        return self


class ManualCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    description: str = Field(min_length=10, max_length=4000)
    category: Literal[CATEGORIES] | None = None  # type: ignore[valid-type]
    paths: list[str] = Field(default_factory=list, max_length=20)
    baseline_run_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def _one_input(self) -> "ManualCase":
        if (self.snapshot_id is None) == (self.workspace_id is None):
            raise ValueError("provide exactly one of snapshot_id or workspace_id")
        if self.workspace_id is not None and self.workspace_revision is None:
            raise ValueError("workspace_revision is required with workspace_id")
        return self
