"""Phase 3 trust rules on the real persistence layer: freshness, resolutions, snapshots and approvals."""

import pytest

from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence import repository
from src.intelligence.contracts import CANONICALIZATION, sha256_hex
from src.intelligence.contracts.v1 import IdeaInput
from src.intelligence.errors import InvalidResolution, SnapshotRejected, VersionConflict

from .fixtures import IDEA


def _full_flow(service, project, user):
    service.generate_requirements(project, user)
    service.generate_clarifications(project, user)
    open_qs = service.list_clarifications(project, "open")
    if open_qs:
        service.answer_clarifications(project, [(q.key, f"Answer to {q.key}") for q in open_qs], user)
    service.generate_requirements(project, user)
    for step in (
        service.generate_srs,
        service.generate_feasibility,
        service.generate_technology,
        service.generate_architecture,
    ):
        step(project, user)


def _ready(service, project, user):
    _full_flow(service, project, user)
    spec = service.build_specification(project)
    assert spec.validation.ready_for_planning, spec.validation.errors
    return spec


def _snapshot(service, project, user):
    _ready(service, project, user)
    return service.snapshot_specification(project, user)


def test_answering_a_question_after_generation_makes_the_spec_not_ready(service, idea_project, user):
    """Review finding P4: an answer given after requirements must not leave the spec ready."""
    _ready(service, idea_project, user)
    q = repository.add_question(
        service.db,
        project_id=idea_project.id,
        key="Q-900",
        category="scope",
        question="Late question?",
        reason="r",
        priority="low",
        blocks_architecture=False,
        related_requirement_ids=[],
        source="llm",
        status="open",
    )
    service.db.commit()
    service.answer_clarifications(idea_project, [(q.key, "Late answer")], user)
    codes = {e.code for e in service.build_specification(idea_project).validation.errors}
    assert {"STALE_REQUIREMENTS", "STALE_SRS", "STALE_ARCHITECTURE"} <= codes


def test_revising_the_idea_makes_the_spec_not_ready(service, idea_project, user):
    """Review finding P3: a new idea revision must not leave old requirements current."""
    _ready(service, idea_project, user)
    service.submit_idea(idea_project, IdeaInput.model_validate({**IDEA, "title": "FitSlot Pro"}), user)
    codes = {e.code for e in service.build_specification(idea_project).validation.errors}
    assert "STALE_REQUIREMENTS" in codes and "INCONSISTENT_SOURCE_REVISION" in codes
    assert service.overview(idea_project)["artifacts"]["requirements"]["stale_reasons"] == ["IDEA_REVISED"]


def test_dismissing_a_blocking_question_requires_an_assumption(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    blocking = next(q for q in service.generate_clarifications(idea_project, user) if q.blocks_architecture)
    with pytest.raises(InvalidResolution):
        service.dismiss_clarification(idea_project, blocking.key, "later", user)
    with pytest.raises(InvalidResolution):
        service.dismiss_clarification(idea_project, blocking.key, "later", user, assumption="short")
    q = service.dismiss_clarification(
        idea_project, blocking.key, "later", user, assumption="Deploy on a single managed cloud region"
    )
    assert q.status == "dismissed" and q.latest_assumption == "Deploy on a single managed cloud region"
    record = next(r for r in service.build_specification(idea_project).clarifications if r.id == blocking.key)
    assert record.assumption == "Deploy on a single managed cloud region"


def test_each_resolution_increments_the_clarification_revision(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    qs = service.generate_clarifications(idea_project, user)
    assert service.clarification_revision(idea_project) == 0
    service.answer_clarifications(idea_project, [(qs[0].key, "a"), (qs[1].key, "b")], user)
    service.answer_clarifications(idea_project, [(qs[0].key, "a2")], user)
    assert service.clarification_revision(idea_project) == 3
    assert [a.answer for a in service._question(idea_project, qs[0].key).answers] == ["a", "a2"]


def test_snapshot_records_canonical_hash_and_source_revisions(service, idea_project, user):
    snap = _snapshot(service, idea_project, user)
    assert snap.content_sha256 == sha256_hex(snap.content) and snap.meta["canonicalization"] == CANONICALIZATION
    assert snap.based_on["idea"] == 1 and "clarifications" in snap.based_on
    assert {"requirements", "srs", "feasibility", "technology", "architecture"} <= set(snap.based_on)
    assert service.snapshot_is_current(idea_project, snap)


def test_approval_is_bound_to_version_and_hash(service, idea_project, user):
    snap = _snapshot(service, idea_project, user)
    with pytest.raises(SnapshotRejected) as exc:
        service.decide_specification(
            idea_project, 1, decision="approved", content_sha256="0" * 64, note=None, actor=user
        )
    assert exc.value.code == "HASH_MISMATCH"
    approval = service.decide_specification(
        idea_project, 1, decision="approved", content_sha256=snap.content_sha256, note="Looks right", actor=user
    )
    assert (approval.decision, approval.snapshot_version, approval.decided_by) == ("approved", 1, user.id)
    again = service.decide_specification(
        idea_project, 1, decision="approved", content_sha256=snap.content_sha256, note=None, actor=user
    )
    assert again.id == approval.id  # idempotent
    with pytest.raises(VersionConflict):
        service.decide_specification(
            idea_project, 1, decision="rejected", content_sha256=snap.content_sha256, note=None, actor=user
        )


def test_a_not_ready_or_stale_snapshot_cannot_be_approved(service, idea_project, user):
    service.generate_requirements(idea_project, user)
    not_ready = service.snapshot_specification(idea_project, user)
    with pytest.raises(SnapshotRejected) as exc:
        service.decide_specification(
            idea_project,
            not_ready.version,
            decision="approved",
            content_sha256=not_ready.content_sha256,
            note=None,
            actor=user,
        )
    assert exc.value.code == "NOT_READY"
    rejected = service.decide_specification(
        idea_project,
        not_ready.version,
        decision="rejected",
        content_sha256=not_ready.content_sha256,
        note="incomplete",
        actor=user,
    )
    assert rejected.decision == "rejected"

    snap = _snapshot(service, idea_project, user)
    service.submit_idea(idea_project, IdeaInput.model_validate({**IDEA, "title": "Changed"}), user)
    with pytest.raises(SnapshotRejected) as exc:
        service.decide_specification(
            idea_project, snap.version, decision="approved", content_sha256=snap.content_sha256, note=None, actor=user
        )
    assert exc.value.code == "STALE_SNAPSHOT"


def test_tampered_snapshot_is_detected(service, idea_project, user, db):
    snap = _snapshot(service, idea_project, user)
    content = dict(snap.content)
    content["project"] = {**content["project"], "name": "Hijacked"}
    snap.content = content
    db.commit()
    assert not service.verify_snapshot_integrity(snap)
    with pytest.raises(SnapshotRejected) as exc:
        service.decide_specification(
            idea_project, snap.version, decision="approved", content_sha256=snap.content_sha256, note=None, actor=user
        )
    assert exc.value.code == "SNAPSHOT_TAMPERED"


def test_boom_accepts_only_after_approval_and_rejects_once_stale(service, idea_project, user):
    snap = _snapshot(service, idea_project, user)
    source = service.snapshot_source(idea_project)
    ids = {"project_id": idea_project.id, "organization_id": idea_project.organization_id, "version": snap.version}
    with pytest.raises(SpecificationRejected) as exc:
        accept_snapshot(source, **ids)
    assert exc.value.code == "NOT_APPROVED"
    service.decide_specification(
        idea_project, snap.version, decision="approved", content_sha256=snap.content_sha256, note=None, actor=user
    )
    assert accept_snapshot(source, **ids).specification.project.name == idea_project.name
    service.submit_idea(idea_project, IdeaInput.model_validate({**IDEA, "title": "Changed later"}), user)
    with pytest.raises(SpecificationRejected) as exc:
        accept_snapshot(source, **ids)
    assert exc.value.code == "STALE_SNAPSHOT"
