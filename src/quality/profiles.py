"""
Versioned quality profiles and the check catalog (Phase 7).

A profile is data: which checks run, which of them are REQUIRED for a PASS,
which findings block the gate, and what may be waived. Profiles are
identified by (id, version); a project may add an admin-approved, versioned
override (stored in quality_policies), which is recorded on every run.
"""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contracts import CATEGORIES, CONFIDENCES, SEVERITIES


@dataclass(frozen=True)
class CheckSpec:
    check_id: str
    family: str  # Boom task that runs it
    title: str
    category: str
    executes_code: bool  # True: runs only inside the Assembly Sandbox
    description: str


CHECKS: dict[str, CheckSpec] = {
    c.check_id: c
    for c in (
        CheckSpec("build", "build", "Build verification", "build", True, "Builds/compiles the project in the sandbox."),
        CheckSpec(
            "tests",
            "tests",
            "Test execution",
            "tests",
            True,
            "Runs the test suite in the sandbox and parses a structured report (JUnit XML or the harness report).",
        ),
        CheckSpec(
            "lint",
            "lint",
            "Lint",
            "lint",
            True,
            "Runs the linter in the sandbox (project configuration and plugins are loaded there, never on the host).",
        ),
        CheckSpec("format", "lint", "Formatting", "format", True, "Checks formatting in the sandbox; never rewrites."),
        CheckSpec("typecheck", "lint", "Type checking", "types", True, "Runs the type checker in the sandbox."),
        CheckSpec(
            "dependency_vulnerabilities",
            "dependencies",
            "Dependency vulnerabilities",
            "dependencies",
            False,
            "Matches exact dependency versions from manifests and lockfiles against an offline advisory database.",
        ),
        CheckSpec(
            "secrets",
            "secrets",
            "Secret detection",
            "secrets",
            False,
            "Scans source without executing it; values are redacted.",
        ),
        CheckSpec(
            "sast",
            "sast",
            "Static security analysis",
            "security",
            False,
            "Deterministic AST and pattern rules; static indicators, not confirmed vulnerabilities.",
        ),
        CheckSpec(
            "api_contract",
            "api_contract",
            "API contract",
            "api",
            False,
            "Route declarations, OpenAPI consistency and baseline compatibility (static).",
        ),
        CheckSpec(
            "migrations_static",
            "migrations",
            "Migration graph",
            "migrations",
            False,
            "Migration chain consistency (parents, heads, cycles) from source.",
        ),
        CheckSpec(
            "migrations_runtime",
            "migrations",
            "Migration upgrade/downgrade",
            "migrations",
            True,
            "Upgrade, downgrade and re-upgrade against a disposable database created inside the sandbox.",
        ),
        CheckSpec(
            "architecture",
            "architecture",
            "Architecture policy",
            "architecture",
            False,
            "Evaluates the project's architecture policy against resolved imports.",
        ),
        CheckSpec(
            "accessibility",
            "accessibility",
            "Accessibility (static)",
            "accessibility",
            False,
            "Static markup checks; not a compliance assessment.",
        ),
        CheckSpec(
            "performance",
            "performance",
            "Performance signals",
            "performance",
            False,
            "Build/test duration, resources and static asset size from this run; not a production benchmark.",
        ),
    )
}
FAMILIES = (
    "build",
    "tests",
    "lint",
    "migrations",
    "dependencies",
    "secrets",
    "sast",
    "api_contract",
    "architecture",
    "accessibility",
    "performance",
)
EXECUTION_FAMILIES = ("build", "tests", "lint", "migrations")


class GateRule(BaseModel):
    """Open (not suppressed / accepted) findings in `category` at or above both thresholds block the gate."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    category: str
    min_severity: str
    min_confidence: str = "low"
    kinds: tuple[str, ...] | None = None  # None: every kind except recommendations

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"unknown category {v!r}")
        return v

    @field_validator("min_severity")
    @classmethod
    def _sev(cls, v: str) -> str:
        if v not in SEVERITIES:
            raise ValueError(f"unknown severity {v!r}")
        return v

    @field_validator("min_confidence")
    @classmethod
    def _conf(cls, v: str) -> str:
        if v not in CONFIDENCES:
            raise ValueError(f"unknown confidence {v!r}")
        return v


@dataclass(frozen=True)
class Profile:
    profile_id: str
    version: int
    title: str
    description: str
    checks: tuple[str, ...]
    required: tuple[str, ...]
    gate_rules: tuple[GateRule, ...]
    #: Severities that may be accepted as a risk (suppression as a false positive is always possible,
    #: by an owner/admin with a reason). Critical findings can never be accepted as a risk.
    accept_risk_max_severity: str
    min_conclusive_ratio: float  # of applicable required checks; below it the gate is INCOMPLETE
    limits: dict[str, int]  # sandbox limits per execution

    @property
    def key(self) -> str:
        return f"{self.profile_id}@{self.version}"

    def view(self) -> dict[str, Any]:
        return {
            "id": self.profile_id,
            "version": self.version,
            "key": self.key,
            "title": self.title,
            "description": self.description,
            "checks": [
                {
                    "id": c,
                    "title": CHECKS[c].title,
                    "required": c in self.required,
                    "executes_code": CHECKS[c].executes_code,
                }
                for c in self.checks
            ],
            "gate_rules": [r.model_dump() for r in self.gate_rules],
            "accept_risk_max_severity": self.accept_risk_max_severity,
            "min_conclusive_ratio": self.min_conclusive_ratio,
            "limits": dict(self.limits),
        }


_SECRETS = GateRule(category="secrets", min_severity="high")
_STANDARD = (
    "build",
    "tests",
    "lint",
    "format",
    "typecheck",
    "dependency_vulnerabilities",
    "secrets",
    "sast",
    "architecture",
)

PROFILES: dict[tuple[str, int], Profile] = {
    (p.profile_id, p.version): p
    for p in (
        Profile(
            "quick",
            1,
            "Quick Check",
            "Rapid developer feedback: syntax/build validation, formatting, lint, secrets, static security "
            "indicators and unit tests where configured.",
            checks=("build", "format", "lint", "secrets", "sast", "tests"),
            required=("build", "format", "lint", "secrets"),
            gate_rules=(_SECRETS, GateRule(category="security", min_severity="critical")),
            accept_risk_max_severity="high",
            min_conclusive_ratio=1.0,
            limits={"wall_clock_seconds": 300, "memory_mib": 1024, "max_processes": 256, "cpu_millicores": 1000},
        ),
        Profile(
            "standard",
            1,
            "Standard Verification",
            "Ordinary engineering changes: build, tests, lint, formatting, type checking, dependency "
            "vulnerabilities, secrets, static security and architecture policy.",
            checks=_STANDARD,
            required=_STANDARD,
            gate_rules=(
                _SECRETS,
                GateRule(category="security", min_severity="critical"),
                GateRule(category="dependencies", min_severity="high", kinds=("scanner_result",)),
                GateRule(category="architecture", min_severity="medium", kinds=("policy_violation",)),
            ),
            accept_risk_max_severity="high",
            min_conclusive_ratio=1.0,
            limits={"wall_clock_seconds": 900, "memory_mib": 2048, "max_processes": 512, "cpu_millicores": 2000},
        ),
        Profile(
            "comprehensive",
            1,
            "Comprehensive Verification",
            "Release candidates: everything in Standard plus API contract, migration graph and disposable-database "
            "migration checks, stricter security thresholds, accessibility and performance signals.",
            checks=(
                *_STANDARD,
                "api_contract",
                "migrations_static",
                "migrations_runtime",
                "accessibility",
                "performance",
            ),
            required=(*_STANDARD, "api_contract", "migrations_static", "migrations_runtime"),
            gate_rules=(
                _SECRETS,
                GateRule(category="security", min_severity="high", min_confidence="high"),
                GateRule(category="dependencies", min_severity="medium", kinds=("scanner_result",)),
                GateRule(category="architecture", min_severity="medium", kinds=("policy_violation",)),
                GateRule(category="api", min_severity="high", kinds=("policy_violation",)),
                GateRule(category="migrations", min_severity="high", kinds=("policy_violation",)),
            ),
            accept_risk_max_severity="medium",
            min_conclusive_ratio=1.0,
            limits={"wall_clock_seconds": 1800, "memory_mib": 4096, "max_processes": 1024, "cpu_millicores": 4000},
        ),
    )
}


class ProfileOverride(BaseModel):
    """A project's admin-approved changes to a profile (versioned in quality_policies)."""

    model_config = ConfigDict(extra="forbid")
    add_checks: list[str] = Field(default_factory=list, max_length=20)
    require: list[str] = Field(default_factory=list, max_length=20)
    unrequire: list[str] = Field(default_factory=list, max_length=20)
    extra_gate_rules: list[GateRule] = Field(default_factory=list, max_length=20)
    limits: dict[str, int] = Field(default_factory=dict, max_length=6)

    @field_validator("add_checks", "require", "unrequire")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        unknown = sorted(set(v) - set(CHECKS))
        if unknown:
            raise ValueError(f"unknown checks: {unknown}")
        return v


class UnknownProfile(ValueError):
    pass


def get_profile(profile_id: str, version: int) -> Profile:
    try:
        return PROFILES[(profile_id, version)]
    except KeyError:
        raise UnknownProfile(f"unknown quality profile {profile_id}@{version}") from None


def resolve(profile: Profile, override: dict[str, Any] | None) -> dict[str, Any]:
    """The effective, fully explicit profile recorded on the run (the gate evaluates only this document)."""
    doc = profile.view()
    checks = list(profile.checks)
    required = set(profile.required)
    rules = [r.model_dump() for r in profile.gate_rules]
    limits = dict(profile.limits)
    if override:
        o = ProfileOverride.model_validate(override)
        checks += [c for c in o.add_checks + o.require if c not in checks]
        required |= set(o.require)
        required -= set(o.unrequire)
        rules += [r.model_dump() for r in o.extra_gate_rules]
        limits.update(o.limits)
    doc.update(
        {
            "checks": [
                {"id": c, "title": CHECKS[c].title, "required": c in required, "executes_code": CHECKS[c].executes_code}
                for c in checks
            ],
            "gate_rules": rules,
            "limits": limits,
            "override_applied": bool(override),
        }
    )
    return deepcopy(doc)


def required_checks(resolved: dict[str, Any]) -> list[str]:
    return [c["id"] for c in resolved["checks"] if c["required"]]


def profile_checks(resolved: dict[str, Any]) -> list[str]:
    return [c["id"] for c in resolved["checks"]]
