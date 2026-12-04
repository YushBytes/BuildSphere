"""
Versioned recovery policies (Phase 8). The default policy is code; a project
may store an admin-approved, versioned policy (recovery_policies). The
effective policy document is recorded on every case and is the only policy a
case's workflow reads.

There is deliberately no auto-approval setting: every repair needs a human
owner/admin approval of the exact proposal hash. PROHIBITED repairs are never
approvable, HIGH risk needs an explicit acknowledgement.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .contracts import CATEGORIES, NOT_SOURCE_REPAIRABLE

POLICY_SCHEMA = "buildsphere.recovery-policy/1"


Risk = Literal["LOW", "MEDIUM", "HIGH"]
Review = Literal["low_confidence", "partial_verification", "unknown_category"]


def _all_risks() -> list[Risk]:
    return ["LOW", "MEDIUM", "HIGH"]


def _all_review_conditions() -> list[Review]:
    return ["low_confidence", "partial_verification", "unknown_category"]


class RecoveryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_: Literal["buildsphere.recovery-policy/1"] = Field(default="buildsphere.recovery-policy/1", alias="schema")
    version: str = Field(default="default-1", min_length=1, max_length=40)
    supported_categories: list[str] = Field(
        default_factory=lambda: [c for c in CATEGORIES if c not in NOT_SOURCE_REPAIRABLE and c != "UNKNOWN"]
    )
    allowed_risk_levels: list[Literal["LOW", "MEDIUM", "HIGH"]] = Field(default_factory=_all_risks)
    max_repair_attempts: int = Field(default=3, ge=1, le=10)  # proposals generated per case
    max_patch_bytes: int = Field(default=64 * 1024, ge=256, le=512 * 1024)
    max_files_changed: int = Field(default=5, ge=1, le=50)
    max_changed_lines: int = Field(default=200, ge=1, le=5000)
    max_llm_tokens_per_case: int = Field(default=300_000, ge=0, le=5_000_000)  # 0: no AI diagnosis or planning
    max_execution_seconds: int = Field(default=600, ge=30, le=3600)  # sandbox wall clock for patch application
    quality_profile: Literal["baseline", "quick", "standard", "comprehensive"] = "baseline"
    rollback: Literal["manual", "automatic_on_failed_verification"] = "manual"
    human_review_on: list[Literal["low_confidence", "partial_verification", "unknown_category"]] = Field(
        default_factory=_all_review_conditions
    )

    def view(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


DEFAULT_POLICY = RecoveryPolicy()


def parse(document: dict[str, Any] | None) -> RecoveryPolicy:
    return RecoveryPolicy.model_validate(document) if document else DEFAULT_POLICY
