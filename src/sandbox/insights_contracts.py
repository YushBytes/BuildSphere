"""Bounded shared context contracts. AI output cannot change observations or execute actions."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FEATURES = ("source", "browser", "api", "runtime", "quality", "recovery")
GATES = [
    "External authentication, recovery and abuse protection require release verification.",
    "External API and customer-owned website verification remain outstanding.",
    "Release-host gVisor, managed secrets, retention/erasure and capacity require verification.",
    "Intermittent PID-exhaustion result collection requires sustained recovery verification.",
    "Human accessibility, physical-device and native redistribution licensing gates remain open.",
    "Product-owner approval remains separate; BuildSphere does not certify production readiness.",
]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


Feature = Literal["source", "browser", "api", "runtime", "quality", "recovery"]


def objective_match(objective: str, category: str) -> bool:
    categories = {
        "security": {"security", "authentication", "ownership", "dependencies", "secrets"},
        "reliability": {"reliability", "contract", "workflow", "persistence", "edge_case", "tests", "build"},
        "usability": {"usability", "accessibility", "performance"},
        "maintainability": {"maintainability", "architecture", "lint", "types", "format", "migrations"},
    }
    return objective == "release" or category in categories.get(objective, set())


def default_required() -> list[Feature]:
    return ["source", "browser", "api", "runtime"]


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    objective: Literal["reliability", "security", "usability", "maintainability", "release"] = "reliability"
    required: list[Feature] = Field(default_factory=default_required, min_length=1, max_length=6)
    capture_runtime_logs: bool = False


class Inference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    story: str = Field(min_length=12, max_length=220)
    impact: str = Field(min_length=8, max_length=140)
    possible_cause: str = Field(min_length=8, max_length=140)
    recommended_action: str = Field(min_length=8, max_length=140)
    uncertainty: str = Field(min_length=8, max_length=140)
    evidence_ids: list[str] = Field(min_length=1, max_length=4)
    revalidation_goal: str = Field(min_length=12, max_length=200)


class Story(BaseModel):
    model_config = ConfigDict(extra="forbid")
    narrative: str = Field(min_length=12, max_length=300)
    uncertainty: str = Field(min_length=8, max_length=160)
    evidence_ids: list[str] = Field(min_length=1, max_length=4)


def readiness(coverage: dict, findings: list[dict], required: list[str]) -> dict:
    missing = [feature for feature in required if coverage[feature]["status"] != "observed"]
    failures = [item["id"] for item in findings if item["state"] in {"observed", "contradictory"}]
    return {
        "state": "observed problems require review"
        if failures
        else "verification incomplete"
        if missing
        else "evidence available for review",
        "required": required,
        "missing_or_partial": missing,
        "observed_findings": failures,
        "mandatory_release_gates": GATES,
        "certification": False,
    }
