"""Specification readiness validation, the Boom intake side of the contract, and module decoupling."""

import ast
from pathlib import Path

import pytest

from src.boom.specification_intake import SpecificationNotReady, accept_specification
from src.intelligence.contracts import IncompatibleContractError
from src.intelligence.contracts.v1 import (
    ArchitectureSpec,
    ClarificationRecord,
    FeasibilityReport,
    RequirementSet,
    TechnologyStack,
)
from src.intelligence.validation import ArtifactInfo, validate_specification

from .fixtures import IDEA, output

ROOT = Path(__file__).resolve().parents[2]


def _validate(**overrides):
    kwargs = dict(
        requirements=RequirementSet.model_validate(output("requirements")),
        requirements_version=2,
        artifacts={
            k: ArtifactInfo(version=1, based_on={"requirements": 2}) for k in ("srs", "feasibility", "technology")
        }
        | {"architecture": ArtifactInfo(version=1, based_on={"requirements": 2, "technology": 1})},
        feasibility=FeasibilityReport.model_validate(output("feasibility")),
        technology=TechnologyStack.model_validate(output("technology")),
        architecture=ArchitectureSpec.model_validate(output("architecture")),
        clarifications=[],
    )
    kwargs.update(overrides)
    return validate_specification(**kwargs)


def _codes(issues):
    return {i.code for i in issues}


def test_complete_specification_is_ready_with_warnings_only():
    v = _validate()
    assert v.ready_for_planning and v.status == "valid_with_warnings"
    assert _codes(v.warnings) == {"UNCONFIRMED_MUST_REQUIREMENTS"}  # NFR-001, BR-001 inferred 'must'


def test_missing_artifacts_are_errors():
    v = _validate(artifacts={}, feasibility=None, technology=None, architecture=None)
    assert not v.ready_for_planning
    assert {"MISSING_SRS", "MISSING_FEASIBILITY", "MISSING_TECHNOLOGY", "MISSING_ARCHITECTURE"} <= _codes(v.errors)


def test_missing_requirements_is_an_error():
    v = _validate(requirements=None, requirements_version=None)
    assert "MISSING_REQUIREMENTS" in _codes(v.errors)


def test_artifacts_derived_from_old_requirements_are_stale():
    v = _validate(requirements_version=3)
    assert {"STALE_SRS", "STALE_FEASIBILITY", "STALE_TECHNOLOGY", "STALE_ARCHITECTURE"} <= _codes(v.errors)


def test_architecture_built_on_an_older_stack_is_a_warning():
    v = _validate(
        artifacts={
            k: ArtifactInfo(version=2, based_on={"requirements": 2}) for k in ("srs", "feasibility", "technology")
        }
        | {"architecture": ArtifactInfo(version=1, based_on={"requirements": 2, "technology": 1})}
    )
    assert "STALE_ARCHITECTURE_STACK" in _codes(v.warnings)


def test_open_blocking_question_blocks_planning_and_non_blocking_warns():
    def q(i, blocking, state="open"):
        return ClarificationRecord(
            id=f"Q-00{i}",
            category="deployment",
            question="?",
            reason="r",
            priority="high",
            blocks_architecture=blocking,
            source="rule",
            status=state,
        )

    v = _validate(clarifications=[q(1, True), q(2, False), q(3, True, "answered"), q(4, True, "dismissed")])
    assert [e.code for e in v.errors] == ["BLOCKING_QUESTION_OPEN"]
    assert "OPEN_QUESTION" in _codes(v.warnings)


def test_not_feasible_blocks_and_insufficient_information_warns():
    data = output("feasibility")
    assert "NOT_FEASIBLE" in _codes(
        _validate(feasibility=FeasibilityReport.model_validate({**data, "overall_assessment": "not_feasible"})).errors
    )
    assert "FEASIBILITY_INSUFFICIENT_INFORMATION" in _codes(
        _validate(
            feasibility=FeasibilityReport.model_validate({**data, "overall_assessment": "insufficient_information"})
        ).warnings
    )


def test_references_to_requirements_outside_the_current_set_are_errors():
    arch = output("architecture")
    arch["components"][0]["requirement_ids"] = ["FR-999"]
    v = _validate(architecture=ArchitectureSpec.model_validate(arch))
    assert "UNKNOWN_REQUIREMENT_REFERENCE" in _codes(v.errors)


def test_functional_requirements_without_a_component_are_reported():
    arch = output("architecture")
    for c in arch["components"]:
        c["requirement_ids"] = [r for r in c.get("requirement_ids", []) if r != "FR-003"]
    v = _validate(architecture=ArchitectureSpec.model_validate(arch))
    assert "UNCOVERED_REQUIREMENTS" in _codes(v.warnings)


# ── Boom intake ─────────────────────────────────────────────────────────────


def _payload(ready=True, project_id="p1"):
    validation = (
        {"status": "valid", "ready_for_planning": True}
        if ready
        else {"status": "invalid", "ready_for_planning": False, "errors": [{"code": "MISSING_SRS", "message": "m"}]}
    )
    return {
        "contract": "buildsphere.project-specification",
        "schema_version": "1.0",
        "generated_at": "2026-12-03T00:00:00Z",
        "project": {"project_id": project_id, "organization_id": "o1", "name": "FitSlot"},
        "source": {"revision": 1, "idea": IDEA},
        "validation": validation,
    }


def test_boom_accepts_a_ready_specification():
    assert accept_specification(_payload(), expected_project_id="p1").project.project_id == "p1"


def test_boom_rejects_a_specification_that_is_not_ready():
    with pytest.raises(SpecificationNotReady, match="MISSING_SRS"):
        accept_specification(_payload(ready=False))


def test_boom_rejects_a_specification_for_another_project():
    with pytest.raises(IncompatibleContractError):
        accept_specification(_payload(project_id="other"), expected_project_id="p1")


def test_boom_rejects_an_incompatible_major_version():
    with pytest.raises(IncompatibleContractError):
        accept_specification({**_payload(), "schema_version": "2.0"})


# ── Decoupling ──────────────────────────────────────────────────────────────


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (a.name for a in node.names)


def test_boom_depends_only_on_the_public_contract_package():
    intelligence_imports = [
        m for m in _imports(ROOT / "src/boom/specification_intake.py") if m.startswith("src.intelligence")
    ]
    assert intelligence_imports and all(m == "src.intelligence.contracts" for m in intelligence_imports)


def test_intelligence_never_imports_boom():
    for path in (ROOT / "src/intelligence").rglob("*.py"):
        assert not any(m.startswith("src.boom") for m in _imports(path)), path


def test_contracts_do_not_depend_on_persistence_or_services():
    for path in (ROOT / "src/intelligence/contracts").glob("*.py"):
        assert not any(
            m.startswith(("sqlalchemy", "src.platform", "src.intelligence.service", "src.intelligence.models"))
            for m in _imports(path)
        ), path
