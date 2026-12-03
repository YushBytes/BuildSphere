"""IntelligenceService against the real persistence layer, with a deterministic scripted LLM."""

import pytest

from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence import repository
from src.intelligence.contracts.v1 import IdeaInput, ProjectSpecification, RequirementSet
from src.intelligence.errors import (
    ArtifactNotFound,
    IntelligenceOutputError,
    PreconditionFailed,
)
from src.intelligence.service import IntelligenceService
from src.llm import LLMUnavailableError
from src.platform.models import AuditLog

from .fixtures import IDEA, ScriptedLLM, output


def _resolve_all(service, project, user):
    open_qs = service.list_clarifications(project, "open")
    if open_qs:
        service.answer_clarifications(project, [(q.key, f"Answer to {q.key}") for q in open_qs], user)


def _full_flow(service, project, user):
    service.generate_requirements(project, user)
    service.generate_clarifications(project, user)
    _resolve_all(service, project, user)
    service.generate_requirements(project, user)  # incorporate the answers (they made v1 stale)
    for step in (
        service.generate_srs,
        service.generate_feasibility,
        service.generate_technology,
        service.generate_architecture,
    ):
        step(project, user)


# ── Idea intake ─────────────────────────────────────────────────────────────


def test_idea_revisions_preserve_the_original_input(service, project, user):
    first, created = service.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    same, created_again = service.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    changed, _ = service.submit_idea(project, IdeaInput.model_validate({**IDEA, "title": "FitSlot 2"}), user)

    assert (created, created_again) == (True, False)
    assert same.id == first.id
    assert changed.revision == 2
    items, total = service.list_ideas(project, limit=10, offset=0)
    assert total == 2 and items[-1].content["title"] == "FitSlot"  # revision 1 kept verbatim


def test_steps_require_their_prerequisites(service, project, user):
    with pytest.raises(PreconditionFailed):
        service.generate_requirements(project, user)
    service.submit_idea(project, IdeaInput.model_validate(IDEA), user)
    for step in (
        service.generate_srs,
        service.generate_feasibility,
        service.generate_technology,
        service.generate_architecture,
        service.generate_clarifications,
    ):
        with pytest.raises(PreconditionFailed):
            step(project, user)
    with pytest.raises(ArtifactNotFound):
        service.latest_artifact(project, "srs")


# ── End-to-end workflow ─────────────────────────────────────────────────────


def test_full_workflow_produces_a_ready_specification_that_boom_accepts(service, idea_project, user, llm):
    _full_flow(service, idea_project, user)

    assert llm.tasks == [
        "requirements",
        "clarifications",
        "requirements",
        "srs",
        "feasibility",
        "technology",
        "architecture",
    ]
    spec = service.build_specification(idea_project)
    assert spec.validation.ready_for_planning, spec.validation.errors
    assert {a.kind for a in spec.artifacts} == {"requirements", "srs", "feasibility", "technology", "architecture"}
    assert spec.unresolved_questions == []
    assert spec.source.idea.title == "FitSlot"

    snapshot = service.snapshot_specification(idea_project, user)
    frozen = ProjectSpecification.model_validate(snapshot.content)
    assert frozen.specification_version == 1
    assert snapshot.meta["ready_for_planning"] is True
    source = service.snapshot_source(idea_project)
    with pytest.raises(SpecificationRejected) as exc:  # not approved yet
        accept_snapshot(source, project_id=idea_project.id, organization_id=idea_project.organization_id, version=1)
    assert exc.value.code == "NOT_APPROVED"
    service.decide_specification(
        idea_project, 1, decision="approved", content_sha256=snapshot.content_sha256, note=None, actor=user
    )
    accepted = accept_snapshot(
        source, project_id=idea_project.id, organization_id=idea_project.organization_id, version=1
    )
    assert accepted.specification.project.name == idea_project.name


def test_every_artifact_records_provenance_and_traceability(service, idea_project, user):
    _full_flow(service, idea_project, user)
    req = service.latest_artifact(idea_project, "requirements")
    assert req.based_on == {"idea": 1, "clarifications": service.clarification_revision(idea_project)}
    assert req.idea_revision == 1
    assert req.meta["provider"] == "fake" and req.meta["model"] == "fake-model-1"
    for kind in ("srs", "feasibility", "technology"):
        assert service.latest_artifact(idea_project, kind).based_on == {"requirements": req.version}
    arch = service.latest_artifact(idea_project, "architecture")
    assert arch.based_on == {"requirements": req.version, "technology": 1}
    assert arch.content["component_diagram_mermaid"].startswith("flowchart LR")
    assert len(req.content_sha256) == 64


def test_architecture_ignores_a_stack_built_from_older_requirements(service, idea_project, user, llm):
    service.generate_requirements(idea_project, user)
    service.generate_technology(idea_project, user)
    service.generate_requirements(idea_project, user)  # requirements v2; stack is now stale
    arch = service.generate_architecture(idea_project, user)
    assert "technology" not in arch.based_on
    assert '"technology_stack"' not in llm.prompts[-1]


def test_regenerating_requirements_makes_derived_artifacts_stale(service, idea_project, user):
    _full_flow(service, idea_project, user)
    service.generate_requirements(idea_project, user)
    spec = service.build_specification(idea_project)
    assert not spec.validation.ready_for_planning
    assert {"STALE_SRS", "STALE_FEASIBILITY", "STALE_TECHNOLOGY", "STALE_ARCHITECTURE"} <= {
        e.code for e in spec.validation.errors
    }
    overview = service.overview(idea_project)
    assert overview["artifacts"]["srs"]["stale"] is True and overview["artifacts"]["requirements"]["version"] == 3


def test_srs_versions_are_retrievable(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    v1 = service.generate_srs(idea_project, user)
    v2 = service.generate_srs(idea_project, user)
    assert (v1.version, v2.version) == (1, 2)
    assert service.artifact_version(idea_project, "srs", 1).id == v1.id
    items, total = service.list_artifact_versions(idea_project, "srs", limit=1, offset=0)
    assert total == 2 and items[0].version == 2
    assert "## 7. Functional requirements" in service.srs_markdown(idea_project, 1)


# ── Requirements specifics ──────────────────────────────────────────────────


def test_unverifiable_explicit_origin_is_relabeled_inferred(service, idea_project, user):
    data = output("requirements")
    data["requirements"][0]["source_excerpt"] = "members can fly to the moon"
    llm = ScriptedLLM({"requirements": [data]})
    row = IntelligenceService(service.db, llm_factory=lambda: llm).generate_requirements(idea_project, user)

    fr1 = [r for r in row.content["requirements"] if r["id"] == "FR-001"][0]
    assert fr1["origin"] == "inferred" and fr1["rationale"]
    assert any("FR-001" in w for w in row.meta["warnings"])
    others = {r["id"]: r["origin"] for r in row.content["requirements"]}
    assert others["FR-002"] == "explicit"  # verifiable excerpts are untouched


def test_answered_clarifications_feed_the_next_requirements_prompt(service, idea_project, user, llm):
    service.generate_requirements(idea_project, user)
    questions = service.generate_clarifications(idea_project, user)
    service.answer_clarifications(idea_project, [(questions[0].key, "Members sign in with Google")], user)
    service.generate_requirements(idea_project, user)
    assert "Members sign in with Google" in llm.prompts[-1]


def test_user_edited_requirements_become_a_new_version(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    edited = output("requirements")
    edited["requirements"][4]["origin"] = "explicit"
    row = service.save_requirements(idea_project, RequirementSet.model_validate(edited), user)
    assert (row.version, row.generated_by, row.based_on) == (
        2,
        "user",
        {"idea": 1, "clarifications": 0, "requirements": 1},
    )


# ── Clarifications ──────────────────────────────────────────────────────────


def test_clarifications_combine_rules_and_llm_without_duplicates(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    first = service.generate_clarifications(idea_project, user)
    by_source = {q.source for q in first}
    assert by_source == {"rule", "llm"}
    assert [q.key for q in first] == [f"Q-{i:03d}" for i in range(1, len(first) + 1)]
    assert {q.category for q in first} >= {"authentication", "payments", "deployment", "scale", "scope"}

    second = service.generate_clarifications(idea_project, user)  # same inputs -> nothing new
    assert second == []
    rounds, total = service.list_artifact_versions(idea_project, "clarification_round", limit=10, offset=0)
    assert total == 2


def test_answer_history_is_preserved_and_dismissal_is_recorded(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    qs = service.generate_clarifications(idea_project, user)
    key = qs[0].key
    service.answer_clarifications(idea_project, [(key, "first answer")], user)
    updated = service.answer_clarifications(idea_project, [(key, "revised answer")], user)[0]
    assert [a.answer for a in updated.answers] == ["first answer", "revised answer"]
    assert updated.latest_answer == "revised answer" and updated.status == "answered"

    dismissed = service.dismiss_clarification(
        idea_project, qs[1].key, "Not relevant yet", user, assumption="Covered by the default hosting plan"
    )
    assert (dismissed.status, dismissed.dismissal_reason) == ("dismissed", "Not relevant yet")


def test_answering_an_unknown_question_writes_nothing(service, idea_project, user, db):
    service.generate_requirements(idea_project, user)
    qs = service.generate_clarifications(idea_project, user)
    with pytest.raises(ArtifactNotFound):
        service.answer_clarifications(idea_project, [(qs[0].key, "ok"), ("Q-999", "nope")], user)
    assert service.list_clarifications(idea_project, "answered") == []


def test_open_blocking_questions_keep_the_specification_not_ready(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    service.generate_clarifications(idea_project, user)
    for step in (
        service.generate_srs,
        service.generate_feasibility,
        service.generate_technology,
        service.generate_architecture,
    ):
        step(idea_project, user)
    spec = service.build_specification(idea_project)
    assert not spec.validation.ready_for_planning
    assert "BLOCKING_QUESTION_OPEN" in {e.code for e in spec.validation.errors}
    assert spec.unresolved_questions


# ── Failure handling ────────────────────────────────────────────────────────


def test_invalid_model_output_persists_nothing(service, idea_project, user, db):
    llm = ScriptedLLM({"requirements": ["not json", "still not json"]})
    with pytest.raises(IntelligenceOutputError):
        IntelligenceService(db, llm_factory=lambda: llm).generate_requirements(idea_project, user)
    assert repository.latest_artifact(db, idea_project.id, "requirements") is None


def test_provider_failure_persists_nothing(service, idea_project, user, db):
    llm = ScriptedLLM({"requirements": [LLMUnavailableError("down")]})
    with pytest.raises(LLMUnavailableError):
        IntelligenceService(db, llm_factory=lambda: llm).generate_requirements(idea_project, user)
    assert repository.latest_artifact(db, idea_project.id, "requirements") is None


def test_generations_are_metered_and_budgets_enforced(service, idea_project, user, settings_env, db):
    from src.llm import LLMBudgetExceededError
    from src.platform.usage.models import UsageLedgerEntry
    from src.platform.usage.service import upsert_budget

    settings_env(LLM_BUDGET_POLICY="enforce")
    with pytest.raises(LLMBudgetExceededError) as no_budget:
        service.generate_requirements(idea_project, user)
    assert no_budget.value.code == "NO_BUDGET_CONFIGURED"
    upsert_budget(
        db,
        organization_id=idea_project.organization_id,
        scope_type="project",
        scope_id=idea_project.id,
        period="hour",
        limit_requests=2,
        limit_tokens=None,
        limit_cost_micros=None,
        enabled=True,
        actor_id=user.id,
    )
    with pytest.raises(LLMBudgetExceededError):  # a project budget alone is not enough under enforce
        service.generate_requirements(idea_project, user)
    upsert_budget(
        db,
        organization_id=idea_project.organization_id,
        scope_type="organization",
        scope_id=idea_project.organization_id,
        period="month",
        limit_requests=None,
        limit_tokens=None,
        limit_cost_micros=None,
        enabled=True,
        actor_id=user.id,
    )
    service.generate_requirements(idea_project, user)
    service.generate_srs(idea_project, user)
    with pytest.raises(LLMBudgetExceededError):
        service.generate_feasibility(idea_project, user)
    service.snapshot_specification(idea_project, user)  # not an LLM generation; still allowed
    db.expire_all()
    rows = db.query(UsageLedgerEntry).filter_by(project_id=idea_project.id).all()
    assert len(rows) == 2 and {r.status for r in rows} == {"settled"} and {r.user_id for r in rows} == {user.id}


def test_mutations_are_audited(service, idea_project, user, db):
    service.generate_requirements(idea_project, user)
    actions = {a.action for a in db.query(AuditLog).filter(AuditLog.project_id == idea_project.id)}
    assert {"intelligence.idea.revised", "intelligence.requirements.created"} <= actions
