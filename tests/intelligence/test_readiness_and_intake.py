"""Provenance, freshness, canonical hashing, content readiness, Boom snapshot intake, decoupling."""

import ast
import copy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence.contracts import (
    CANONICALIZATION,
    ApprovalRecord,
    SnapshotRecord,
    check_specification,
    sha256_hex,
)
from src.intelligence.contracts.v1 import (
    ArchitectureSpec,
    ArtifactRef,
    ClarificationRecord,
    FeasibilityReport,
    IdeaInput,
    ProjectRef,
    ProjectSpecification,
    RequirementSet,
    SourceIdea,
    TechnologyStack,
)
from src.intelligence.freshness import ArtifactVersion, evaluate
from src.intelligence.provenance import check_quote, mark_user_asserted, user_corpus, verify_requirement_set

from .fixtures import IDEA, output

ROOT = Path(__file__).resolve().parents[2]


def _idea():
    return IdeaInput.model_validate(IDEA)


# ── Provenance ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "excerpt,reason",
    [
        ("description", "fewer than"),  # a JSON key of the input, single word
        ("null", "fewer than"),
        ("the", "fewer than"),
        ("trainers manage attendance tracking", "not a verbatim quote"),
        ("small budget gym members", "not a verbatim quote"),  # spans two fields
        (None, "no source excerpt"),
    ],
)
def test_quote_check_rejects_non_quotes(excerpt, reason):
    ok, why = check_quote(excerpt, "Book a class", user_corpus(_idea(), []))
    assert not ok and reason in why


def test_quote_check_requires_lexical_support_from_the_item():
    corpus = user_corpus(_idea(), [])
    ok, why = check_quote("pay monthly memberships online", "Export analytics reports", corpus)
    assert not ok and "shares no content words" in why
    assert check_quote("pay monthly memberships online", "Pay membership", corpus) == (True, "verified")


def test_clarification_answers_and_assumptions_count_as_user_text():
    record = ClarificationRecord(
        id="Q-001",
        category="authentication",
        question="?",
        reason="r",
        priority="high",
        blocks_architecture=True,
        source="rule",
        status="answered",
        answer="Members sign in with Google accounts",
    )
    ok, _ = check_quote("sign in with Google accounts", "Google sign in", user_corpus(_idea(), [record]))
    assert ok


def test_model_supplied_provenance_is_overwritten_and_failures_relabeled():
    data = output("requirements")
    data["requirements"][0]["provenance_check"] = "quote_verified"  # the model claims it
    data["requirements"][0]["source_excerpt"] = "description"
    data["user_roles"][0]["source_excerpt"] = "not in the input at all"
    rs, warnings = verify_requirement_set(RequirementSet.model_validate(data), _idea(), [])
    fr1 = next(r for r in rs.requirements if r.id == "FR-001")
    role = next(r for r in rs.user_roles if r.id == "ROLE-01")
    assert (fr1.origin, fr1.provenance_check) == ("inferred", "quote_unsupported") and fr1.rationale
    assert (role.origin, role.provenance_check) == ("inferred", "quote_unsupported")
    assert any("FR-001" in w for w in warnings) and any("ROLE-01" in w for w in warnings)
    assert next(r for r in rs.requirements if r.id == "NFR-001").provenance_check == "not_applicable"


def test_user_edits_are_marked_user_asserted_not_verified():
    rs = mark_user_asserted(RequirementSet.model_validate(output("requirements")))
    assert {r.provenance_check for r in rs.requirements if r.origin == "explicit"} == {"user_asserted"}


# ── Freshness ───────────────────────────────────────────────────────────────


def _latest(**overrides):
    base = {
        "requirements": ArtifactVersion(2, {"idea": 1, "clarifications": 3}),
        "srs": ArtifactVersion(1, {"requirements": 2}),
        "feasibility": ArtifactVersion(1, {"requirements": 2}),
        "technology": ArtifactVersion(4, {"requirements": 2}),
        "architecture": ArtifactVersion(1, {"requirements": 2, "technology": 4}),
    }
    base.update(overrides)
    return base


def _stale(result):
    return {k: v.reasons for k, v in result.items() if v is not None and not v.fresh}


def test_everything_fresh():
    assert _stale(evaluate(idea_revision=1, clarification_revision=3, latest=_latest())) == {}


def test_new_idea_revision_makes_requirements_and_all_dependents_stale():
    stale = _stale(evaluate(idea_revision=2, clarification_revision=3, latest=_latest()))
    assert stale["requirements"] == ("IDEA_REVISED",)
    assert all(stale[k] == ("REQUIREMENTS_STALE",) for k in ("srs", "feasibility", "technology", "architecture"))


def test_new_clarification_resolution_makes_requirements_stale():
    stale = _stale(evaluate(idea_revision=1, clarification_revision=4, latest=_latest()))
    assert stale["requirements"] == ("CLARIFICATIONS_RESOLVED",)


def test_newer_technology_stales_only_architecture():
    latest = _latest(technology=ArtifactVersion(5, {"requirements": 2}))
    stale = _stale(evaluate(idea_revision=1, clarification_revision=3, latest=latest))
    assert stale == {"architecture": ("TECHNOLOGY_CHANGED",)}


def test_artifact_from_older_requirements_is_stale():
    latest = _latest(srs=ArtifactVersion(1, {"requirements": 1}))
    assert _stale(evaluate(idea_revision=1, clarification_revision=3, latest=latest)) == {
        "srs": ("REQUIREMENTS_CHANGED",)
    }


# ── Canonical hashing ───────────────────────────────────────────────────────


def test_canonical_hash_is_order_independent_and_unicode_normalized():
    assert sha256_hex({"b": 1, "a": [1, "x"]}) == sha256_hex({"a": [1, "x"], "b": 1})
    assert sha256_hex({"name": "Café"}) == sha256_hex({"name": "Café"})  # NFD == NFC
    assert sha256_hex({"a": 1}) != sha256_hex({"a": 2})


def test_canonical_hash_rejects_non_json_values():
    with pytest.raises(ValueError):
        sha256_hex({"x": float("nan")})
    with pytest.raises(TypeError):
        sha256_hex({"x": object()})


# ── Content readiness (contracts/readiness.py) ──────────────────────────────


def _refs(req_version=1, srs_req=1, tech=1, arch_tech=1):
    def ref(kind, version, based_on):
        return ArtifactRef(
            kind=kind,
            artifact_id=f"{kind}-id",
            version=version,
            schema_version="1.1",
            content_sha256="0" * 64,
            based_on=based_on,
        )

    return [
        ref("requirements", req_version, {"idea": 1, "clarifications": 0}),
        ref("srs", 1, {"requirements": srs_req}),
        ref("feasibility", 1, {"requirements": req_version}),
        ref("technology", tech, {"requirements": req_version}),
        ref("architecture", 1, {"requirements": req_version, "technology": arch_tech}),
    ]


def _spec(**overrides):
    data = dict(
        contract="buildsphere.project-specification",
        schema_version="1.1",
        specification_version=1,
        generated_at=datetime.now(UTC),
        project=ProjectRef(project_id="p1", organization_id="o1", name="FitSlot"),
        source=SourceIdea(revision=1, idea=_idea(), clarification_revision=0),
        requirements=RequirementSet.model_validate(output("requirements")),
        feasibility=FeasibilityReport.model_validate(output("feasibility")),
        technology=TechnologyStack.model_validate(output("technology")),
        architecture=ArchitectureSpec.model_validate(output("architecture")),
        artifacts=_refs(),
        clarifications=[],
        validation={"status": "valid", "ready_for_planning": True},
    )
    data.update(overrides)
    return ProjectSpecification(**data)


def _codes(issues):
    return {i.code for i in issues}


def test_complete_specification_has_no_content_errors():
    errors, warnings = check_specification(_spec())
    assert errors == [] and "UNCONFIRMED_MUST_REQUIREMENTS" in _codes(warnings)


def test_empty_specification_is_never_ready_whatever_it_claims():
    errors, _ = check_specification(
        _spec(requirements=None, feasibility=None, technology=None, architecture=None, artifacts=[])
    )
    assert {
        "MISSING_REQUIREMENTS",
        "MISSING_FEASIBILITY",
        "MISSING_TECHNOLOGY",
        "MISSING_ARCHITECTURE",
        "MISSING_SRS",
    } <= _codes(errors)


@pytest.mark.parametrize(
    "refs,code",
    [
        (_refs(srs_req=0), "INCONSISTENT_ARTIFACT_VERSIONS"),
        (_refs(arch_tech=9), "INCONSISTENT_ARTIFACT_VERSIONS"),
        (_refs()[:-1], "MISSING_ARCHITECTURE"),
        (_refs() + _refs()[:1], "DUPLICATE_ARTIFACT_REFERENCE"),
    ],
)
def test_artifact_reference_inconsistencies_are_errors(refs, code):
    assert code in _codes(check_specification(_spec(artifacts=refs))[0])


def test_source_revision_must_match_requirements():
    errors, _ = check_specification(_spec(source=SourceIdea(revision=2, idea=_idea(), clarification_revision=0)))
    assert "INCONSISTENT_SOURCE_REVISION" in _codes(errors)
    errors, _ = check_specification(_spec(source=SourceIdea(revision=1, idea=_idea(), clarification_revision=5)))
    assert "INCONSISTENT_CLARIFICATION_REVISION" in _codes(errors)


def test_blocking_questions_must_be_answered_or_resolved_with_an_assumption():
    def q(status, assumption=None):
        return ClarificationRecord(
            id="Q-001",
            category="deployment",
            question="Where?",
            reason="r",
            priority="high",
            blocks_architecture=True,
            source="rule",
            status=status,
            assumption=assumption,
        )

    assert "BLOCKING_QUESTION_OPEN" in _codes(check_specification(_spec(clarifications=[q("open")]))[0])
    assert "BLOCKING_QUESTION_UNRESOLVED" in _codes(check_specification(_spec(clarifications=[q("dismissed")]))[0])
    assert check_specification(_spec(clarifications=[q("dismissed", "Hosted on AWS")]))[0] == []


def test_not_feasible_is_an_error():
    feas = output("feasibility") | {"overall_assessment": "not_feasible"}
    assert "NOT_FEASIBLE" in _codes(check_specification(_spec(feasibility=FeasibilityReport.model_validate(feas)))[0])


# ── Boom snapshot intake ────────────────────────────────────────────────────


class FakeSource:
    def __init__(
        self,
        content,
        *,
        decision="approved",
        current=True,
        approval_hash=None,
        approval_snapshot="s1",
        canonicalization=CANONICALIZATION,
        stored_hash=None,
        org="o1",
    ):
        self.content = content
        h = sha256_hex(content)
        self.record = SnapshotRecord(
            snapshot_id="s1",
            project_id="p1",
            organization_id=org,
            version=1,
            content=content,
            content_sha256=stored_hash or h,
            canonicalization=canonicalization,
            created_at=datetime.now(UTC),
        )
        self.approval = (
            None
            if decision is None
            else ApprovalRecord(
                approval_id="a1",
                snapshot_id=approval_snapshot,
                snapshot_version=1,
                content_sha256=approval_hash or h,
                canonicalization=CANONICALIZATION,
                decision=decision,
                decided_by="u1",
                decided_at=datetime.now(UTC),
            )
        )
        self.current = current

    def get_snapshot(self, project_id, version):
        return self.record if (project_id, version) == ("p1", 1) else None

    def get_approval(self, snapshot_id):
        return self.approval

    def is_current(self, record):
        return self.current


def _content(**overrides):
    return _spec(**overrides).model_dump(mode="json")


def _accept(source, project="p1", org="o1", version=1):
    return accept_snapshot(source, project_id=project, organization_id=org, version=version)


def test_intake_accepts_an_approved_ready_current_snapshot():
    accepted = _accept(FakeSource(_content()))
    assert accepted.approval_id == "a1" and accepted.specification.project.name == "FitSlot"


def _rejected(source, **kwargs):
    with pytest.raises(SpecificationRejected) as exc:
        _accept(source, **kwargs)
    return exc.value.code


def test_intake_ignores_the_embedded_validation_flag():
    content = _content(requirements=None, artifacts=[])
    content["validation"] = {"status": "valid", "ready_for_planning": True, "errors": [], "warnings": []}
    assert _rejected(FakeSource(content)) == "NOT_READY"


@pytest.mark.parametrize(
    "kwargs,code",
    [
        ({"decision": None}, "NOT_APPROVED"),
        ({"decision": "rejected"}, "NOT_APPROVED"),
        ({"approval_hash": "f" * 64}, "APPROVAL_MISMATCH"),
        ({"approval_snapshot": "other"}, "APPROVAL_MISMATCH"),
        ({"current": False}, "STALE_SNAPSHOT"),
        ({"canonicalization": "other/9"}, "UNSUPPORTED_CANONICALIZATION"),
        ({"stored_hash": "e" * 64}, "HASH_MISMATCH"),
        ({"org": "o2"}, "PROJECT_MISMATCH"),
    ],
)
def test_intake_rejections(kwargs, code):
    assert _rejected(FakeSource(_content(), **kwargs)) == code


def test_intake_detects_tampered_content():
    source = FakeSource(_content())
    tampered = copy.deepcopy(source.content)
    tampered["requirements"]["summary"] = "Something else entirely"
    source.record = SnapshotRecord(**{**source.record.__dict__, "content": tampered})
    assert _rejected(source) == "HASH_MISMATCH"


def test_intake_rejects_wrong_project_version_and_contract():
    assert _rejected(FakeSource(_content()), project="p2") == "SNAPSHOT_NOT_FOUND"
    assert _rejected(FakeSource(_content()), version=2) == "SNAPSHOT_NOT_FOUND"
    assert _rejected(FakeSource(_content(schema_version="2.0"))) == "UNSUPPORTED_CONTRACT"
    assert _rejected(FakeSource(_content(specification_version=7))) == "VERSION_MISMATCH"


# ── Decoupling ──────────────────────────────────────────────────────────────


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (a.name for a in node.names)


def test_boom_depends_only_on_the_public_contract_package():
    for path in (ROOT / "src/boom").rglob("*.py"):
        bad = [m for m in _imports(path) if m.startswith("src.intelligence") and m != "src.intelligence.contracts"]
        assert not bad, (path, bad)


def test_intelligence_never_imports_boom():
    for path in (ROOT / "src/intelligence").rglob("*.py"):
        assert not any(m.startswith("src.boom") for m in _imports(path)), path


def test_contracts_do_not_depend_on_persistence_or_services():
    for path in (ROOT / "src/intelligence/contracts").glob("*.py"):
        assert not any(
            m.startswith(("sqlalchemy", "src.platform", "src.intelligence.service", "src.intelligence.models"))
            for m in _imports(path)
        ), path
