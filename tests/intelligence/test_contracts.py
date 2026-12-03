"""Contract validation: every artifact rejects internally inconsistent content."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.intelligence.contracts import IncompatibleContractError, parse_project_specification
from src.intelligence.contracts.v1 import (
    ArchitectureSpec,
    FeasibilityReport,
    IdeaInput,
    ProjectSpecification,
    RequirementSet,
    SpecificationValidation,
    TechnologyStack,
)

from .fixtures import IDEA, output

SCHEMA_FILE = (
    Path(__file__).resolve().parents[2]
    / "packages"
    / "contracts"
    / "intelligence"
    / "project-specification.v1.schema.json"
)


# ── Idea intake ─────────────────────────────────────────────────────────────


def test_minimal_idea_needs_only_title_and_description():
    idea = IdeaInput.model_validate({"title": " App ", "description": "Something useful"})
    assert idea.title == "App" and idea.target_users == []


@pytest.mark.parametrize(
    "patch",
    [
        {"description": "   "},
        {"description": "x" * 10001},
        {"title": ""},
        {"desired_features": ["f"] * 51},
        {"target_users": "not a list"},
        {"budget": "b" * 501},
    ],
)
def test_idea_input_limits(patch):
    with pytest.raises(ValidationError):
        IdeaInput.model_validate({**IDEA, **patch})


# ── Requirements ────────────────────────────────────────────────────────────


def _req_set(mutate):
    data = output("requirements")
    mutate(data)
    return data


@pytest.mark.parametrize(
    "mutate,message",
    [
        (lambda d: d["requirements"][0].update(id="NFR-009"), "prefix"),
        (lambda d: d["requirements"][3].update(category=None), "category"),
        (lambda d: d["requirements"][3].update(rationale=None), "rationale"),
        (lambda d: d["requirements"][0].update(acceptance_criteria=[]), "acceptance criterion"),
        (lambda d: d["requirements"].append(dict(d["requirements"][0])), "duplicate"),
        (lambda d: d["user_stories"][0].update(requirement_ids=["FR-999"]), "unknown requirement"),
        (lambda d: d["user_stories"][0].update(role_id="ROLE-99"), "unknown role"),
        (lambda d: d["features"][0].update(requirement_ids=["FR-404"]), "unknown requirement"),
        (
            lambda d: d.update(
                requirements=[r for r in d["requirements"] if r["type"] != "functional"],
                features=[],
                user_stories=[],
                assumptions=[],
                risks=[],
            ),
            "functional",
        ),
        (lambda d: d["requirements"][0].update(confidence=1.5), "less than or equal"),
    ],
)
def test_requirement_set_rejects_inconsistencies(mutate, message):
    with pytest.raises(ValidationError) as exc:
        RequirementSet.model_validate(_req_set(mutate))
    assert message in str(exc.value)


def test_requirement_set_ignores_unknown_fields_for_forward_compatibility():
    data = output("requirements")
    data["future_field"] = {"x": 1}
    assert "future_field" not in RequirementSet.model_validate(data).model_dump()


# ── Feasibility / technology / architecture ─────────────────────────────────


def test_feasibility_requires_each_dimension_exactly_once():
    data = output("feasibility")
    data["dimensions"][1] = dict(data["dimensions"][0])
    with pytest.raises(ValidationError, match="exactly once"):
        FeasibilityReport.model_validate(data)


def test_feasibility_effort_estimate_requires_assumptions():
    data = output("feasibility")
    data["effort_estimate"]["assumptions"] = []
    with pytest.raises(ValidationError):
        FeasibilityReport.model_validate(data)


def test_technology_requires_every_category_once():
    data = output("technology")
    data["recommendations"] = data["recommendations"][:-1]
    with pytest.raises(ValidationError):
        TechnologyStack.model_validate(data)


def test_technology_recommendation_must_state_trade_offs():
    data = output("technology")
    data["recommendations"][0]["trade_offs"] = []
    with pytest.raises(ValidationError, match="trade-off"):
        TechnologyStack.model_validate(data)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["data_flows"][0].update(target="CMP-99"),
        lambda d: d["components"][0].update(depends_on=["CMP-01"]),
        lambda d: d["components"].append(dict(d["components"][0])),
        lambda d: d["api_boundaries"][0].update(owner_component_id="CMP-77"),
    ],
)
def test_architecture_rejects_broken_component_references(mutate):
    data = output("architecture")
    mutate(data)
    with pytest.raises(ValidationError):
        ArchitectureSpec.model_validate(data)


# ── Specification validation object ─────────────────────────────────────────


def test_specification_validation_status_must_match_errors():
    with pytest.raises(ValidationError):
        SpecificationValidation(status="valid", ready_for_planning=True, errors=[{"code": "X", "message": "m"}])
    with pytest.raises(ValidationError):
        SpecificationValidation(status="invalid", ready_for_planning=False)


# ── Version compatibility ───────────────────────────────────────────────────


def _spec_payload(**overrides):
    payload = {
        "contract": "buildsphere.project-specification",
        "schema_version": "1.0",
        "generated_at": "2026-12-03T00:00:00Z",
        "project": {"project_id": "p1", "organization_id": "o1", "name": "FitSlot"},
        "source": {"revision": 1, "idea": IDEA},
        "validation": {"status": "valid", "ready_for_planning": True},
    }
    payload.update(overrides)
    return payload


def test_parse_accepts_same_major_and_ignores_unknown_minor_fields():
    spec = parse_project_specification(_spec_payload(schema_version="1.7", added_in_1_7={"x": 1}))
    assert spec.project.project_id == "p1"


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": "2.0"},
        {"schema_version": "one"},
        {"schema_version": "1"},
        {"contract": "something-else"},
    ],
)
def test_parse_rejects_incompatible_payloads(overrides):
    with pytest.raises(IncompatibleContractError):
        parse_project_specification(_spec_payload(**overrides))


def test_parse_rejects_non_object():
    with pytest.raises(IncompatibleContractError):
        parse_project_specification(["not", "an", "object"])


def test_published_json_schema_matches_the_contract_model():
    """packages/contracts holds the published schema; regenerate with scripts/export_contracts.py."""
    published = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    assert published == ProjectSpecification.model_json_schema()
