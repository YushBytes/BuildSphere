"""Composition layer: crash recovery without duplicate provider calls, cancellation, gates, planning safety."""

import ast
from pathlib import Path

import pytest

from src.boom.engine import service as engine
from src.boom.engine.models import Task, WorkflowRun
from src.boom.planning import build_plan
from src.intelligence.contracts import ProjectSpecification
from src.intelligence.contracts.v1 import IdeaInput
from src.intelligence.service import IntelligenceService
from src.platform.database import get_session_factory
from src.workflows.definitions import BRIEF, PLAN, build_registry
from src.workflows.intelligence import SpecificationApprovalGate
from tests.intelligence.fixtures import IDEA, ScriptedLLM
from tests.workflow_support import Clock, run_until_settled

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def llm():
    return ScriptedLLM()


@pytest.fixture()
def registry(llm):
    return build_registry(provider_factory=lambda: llm)


@pytest.fixture()
def idea_project(db, project, user, llm):
    IntelligenceService(db, llm_factory=lambda: llm).submit_idea(project, IdeaInput.model_validate(IDEA), user)
    return project


def _start(db, registry, project, user, workflow=BRIEF, **kwargs):
    run, _ = engine.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=workflow,
        actor_id=user.id,
        **kwargs,
    )
    return run


def _tasks(db, run):
    db.expire_all()
    return {t.key: t for t in db.query(Task).filter(Task.run_id == run.id)}


def _ready_and_approved(db, registry, project, user, llm):
    """Runs the brief twice (resolving clarifications in between) and approves the snapshot."""
    svc = IntelligenceService(db, llm_factory=lambda: llm)
    run_until_settled(registry, _start(db, registry, project, user).id)
    for q in svc.list_clarifications(project, status="open"):
        svc.answer_clarifications(project, [(q.key, f"A clear answer for {q.key}")], user)
    run = _start(db, registry, project, user)
    assert run_until_settled(registry, run.id) == "waiting_approval"
    snap = _tasks(db, run)["snapshot"].result
    svc.decide_specification(
        project, snap["version"], decision="approved", content_sha256=snap["content_sha256"], note=None, actor=user
    )
    engine.resolve_gate(db, registry, run.id, "approval", approved=True, actor="user:test")
    return snap


def test_definitions_are_registered_and_valid(registry):
    brief = registry.get_workflow(BRIEF)
    assert [t.key for t in brief.tasks] == [
        "requirements",
        "clarifications",
        "srs",
        "feasibility",
        "technology",
        "architecture",
        "snapshot",
        "approval",
    ]
    assert registry.get_workflow(PLAN).tasks[0].task_type == "boom.engineering_plan"


def test_a_crashed_attempt_reuses_the_stored_artifact_instead_of_calling_the_provider_again(
    db, registry, idea_project, user, llm
):
    run = _start(db, registry, idea_project, user)
    clock = Clock()
    s1 = get_session_factory()()
    claim = engine.claim_next(s1, registry, worker_id="crashing", lease_seconds=30, now=clock())
    assert engine.start(s1, claim, now=clock())
    ctx = engine.build_context(s1, claim, clock)
    registry.get_handler("intelligence.requirements", 1).run(ctx)  # artifact stored, then the worker "dies"
    s1.close()
    assert llm.tasks == ["requirements"]
    clock.advance(31)
    run_until_settled(registry, run.id, clock=clock)
    tasks = _tasks(db, run)
    assert tasks["requirements"].status == "succeeded" and tasks["requirements"].attempt_count == 2
    assert llm.tasks.count("requirements") == 1  # the retry reused the artifact (producer_task_id)


def test_cancelling_a_brief_stops_further_generation(db, registry, idea_project, user, llm):
    run = _start(db, registry, idea_project, user)

    def cancel_then_answer(prompt):
        s = get_session_factory()()
        engine.cancel_run(s, registry, run.id, actor="user:test")
        s.close()
        from tests.intelligence.fixtures import output

        return output("requirements")

    llm.scripts["requirements"] = [cancel_then_answer]
    assert run_until_settled(registry, run.id) == "cancelled"
    tasks = _tasks(db, run)
    assert {t.status for t in tasks.values()} == {"cancelled"}
    assert llm.tasks == ["requirements"]  # nothing after the cancellation reached the provider


def test_the_gate_never_approves_by_itself(db, registry, idea_project, user, llm):
    svc = IntelligenceService(db, llm_factory=lambda: llm)
    run_until_settled(registry, _start(db, registry, idea_project, user).id)
    for q in svc.list_clarifications(idea_project, status="open"):
        svc.answer_clarifications(idea_project, [(q.key, f"A clear answer for {q.key}")], user)
    run = _start(db, registry, idea_project, user)
    assert run_until_settled(registry, run.id) == "waiting_approval"
    gate = SpecificationApprovalGate()
    db.expire_all()
    assert gate.evaluate(db, db.get(WorkflowRun, run.id), _tasks(db, run)["approval"]).action == "wait"
    assert svc.approval_for(svc.latest_artifact(idea_project, "specification")) is None


def test_planning_rejects_a_snapshot_that_became_stale_before_execution(db, registry, idea_project, user, llm):
    snap = _ready_and_approved(db, registry, idea_project, user, llm)
    from src.intelligence.contracts import SnapshotRecord  # noqa: F401 — contract types only

    source = IntelligenceService(db).snapshot_source(idea_project)
    record = source.get_snapshot(idea_project.id, snap["version"])
    run = _start(
        db,
        registry,
        idea_project,
        user,
        workflow=PLAN,
        run_input={"snapshot_version": snap["version"]},
        snapshot=(record.snapshot_id, record.version, record.content_sha256),
    )
    # The project changes after the planning run was accepted but before it executes.
    IntelligenceService(db).submit_idea(idea_project, IdeaInput.model_validate({**IDEA, "title": "FitSlot 2"}), user)
    assert run_until_settled(registry, run.id) == "failed"
    assert _tasks(db, run)["plan"].error_code == "SPEC_STALE_SNAPSHOT"


def test_plans_are_deterministic_and_account_for_every_requirement(db, registry, idea_project, user, llm):
    snap = _ready_and_approved(db, registry, idea_project, user, llm)
    row = IntelligenceService(db).artifact_version(idea_project, "specification", snap["version"])
    spec = ProjectSpecification.model_validate(row.content)
    a = build_plan(spec, snapshot_version=row.version, snapshot_sha256=row.content_sha256)
    b = build_plan(spec, snapshot_version=row.version, snapshot_sha256=row.content_sha256)
    assert a == b and a["plan_sha256"] == b["plan_sha256"]
    planned = {r["id"] for ws in a["workstreams"] for r in ws["requirements"]} | set(a["unassigned_requirements"])
    assert planned == {r.id for r in spec.requirements.requirements}
    order = [ws["component_id"] for ws in a["workstreams"]]
    for ws in a["workstreams"]:  # a component comes after everything it depends on
        assert all(order.index(dep) < order.index(ws["component_id"]) for dep in ws["depends_on_components"])


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (a.name for a in node.names)


def test_only_the_composition_layer_knows_both_sides():
    for package in ("src/intelligence", "src/boom", "src/platform", "src/llm"):
        for path in (ROOT / package).rglob("*.py"):
            assert not any(m.startswith("src.workflows") for m in _imports(path)), path
