"""
Worker lease safety: owner-checked release/renewal, a heartbeat that keeps
a long-running stage's claim alive, and discarding the result of a stage
whose worker lost its claim to another worker.
"""
import time
from datetime import datetime, timezone

import src.boom.stages.generate_stage as generate_stage_module
import src.boom.stages.intent_stage as intent_stage_module
from src.boom.models import BoomRun
from src.boom.models.enums import BoomRunStatus, StageName, StageStatus
from src.boom.queue import DatabaseQueue
from src.boom.repositories import runs as runs_repo
from src.boom.repositories import stages as stages_repo
from src.boom.services import runs_service
from src.boom.workers.executor import RunExecutor
from src.boom.workers.lease import Lease
from src.boom.workers.worker import Worker
from src.platform.database import get_session_factory
from src.platform.services.plugins import sync_registry

VALID_MANIFEST = {
    "business_type": "gym", "business_name": "IronWorks", "plugins": ["google_auth"],
    "db_tables": [], "ui_components": [], "api_routes": [], "env_vars": [],
}


def _now():
    return datetime.now(timezone.utc)


def _new_run(db, project, user):
    sync_registry(db)
    run, _ = runs_service.create_run(db, project=project, description="a gym app", actor=user)
    return run


def _take_over(run_id: str, worker_id: str) -> None:
    """Another worker reclaims the run (as if this worker's lease had gone stale)."""
    session = get_session_factory()()
    try:
        session.query(BoomRun).filter(BoomRun.id == run_id).update({"locked_by": worker_id, "locked_at": _now()})
        session.commit()
    finally:
        session.close()


def _locked_by(run_id: str):
    session = get_session_factory()()
    try:
        return session.get(BoomRun, run_id).locked_by
    finally:
        session.close()


def test_release_lock_with_worker_id_never_clears_another_workers_lock(db, project, user):
    run = _new_run(db, project, user)
    DatabaseQueue().claim_next(db, worker_id="w1")
    _take_over(run.id, "w2")

    runs_repo.release_lock(db, run.id, worker_id="w1")
    assert _locked_by(run.id) == "w2"

    runs_repo.release_lock(db, run.id, worker_id="w2")
    assert _locked_by(run.id) is None


def test_renew_lease_fails_after_takeover(db, project, user):
    run = _new_run(db, project, user)
    DatabaseQueue().claim_next(db, worker_id="w1")
    assert runs_repo.renew_lease(db, run.id, worker_id="w1", now=_now()) is True

    _take_over(run.id, "w2")
    assert runs_repo.renew_lease(db, run.id, worker_id="w1", now=_now()) is False


def test_stage_result_is_discarded_when_lease_was_lost_mid_stage(db, project, user, monkeypatch):
    run = _new_run(db, project, user)
    claimed = DatabaseQueue().claim_next(db, worker_id="w1")

    def slow_intent(description):
        _take_over(run.id, "w2")  # w1 stalls long enough that w2 reclaims the run
        return dict(VALID_MANIFEST)

    monkeypatch.setattr(intent_stage_module, "parse_intent", slow_intent)
    lease = Lease(run_id=run.id, worker_id="w1", session_factory=get_session_factory(), renew_interval_seconds=60)

    RunExecutor().run_to_completion(db, claimed, lease=lease)

    check = get_session_factory()()
    try:
        intent = stages_repo.get_by_run_and_name(check, run_id=run.id, name=StageName.INTENT)
        assert intent.status == StageStatus.RUNNING   # w1's success was NOT written
        assert intent.output is None
        assert check.get(BoomRun, run.id).status == BoomRunStatus.PLANNING  # not advanced by w1
        assert check.get(BoomRun, run.id).locked_by == "w2"
    finally:
        check.close()
    assert lease.lost is True


def test_heartbeat_keeps_a_long_stage_from_being_reclaimed(db, project, user, monkeypatch):
    run = _new_run(db, project, user)
    claimed = DatabaseQueue().claim_next(db, worker_id="w1")
    stale_after = 1.0
    reclaim_attempts = []

    def long_intent(description):
        time.sleep(stale_after * 1.6)  # longer than the stale timeout
        other = get_session_factory()()
        try:
            reclaim_attempts.append(runs_repo.claim_next(other, worker_id="w2", stale_after_seconds=stale_after, now=_now()))
        finally:
            other.close()
        return dict(VALID_MANIFEST)

    monkeypatch.setattr(intent_stage_module, "parse_intent", long_intent)
    monkeypatch.setattr(generate_stage_module, "generate_project", lambda *a, **k: {"files_generated": 0})
    lease = Lease(run_id=run.id, worker_id="w1", session_factory=get_session_factory(),
                  renew_interval_seconds=stale_after / 5)

    RunExecutor().run_to_completion(db, claimed, lease=lease)

    assert reclaim_attempts == [None]  # w2 could not steal the run while w1 was alive
    db.refresh(claimed)
    assert claimed.status == BoomRunStatus.DONE
    assert lease.lost is False


def test_worker_does_not_release_a_lock_it_lost(db, project, user, monkeypatch):
    run = _new_run(db, project, user)

    def stalled_intent(description):
        _take_over(run.id, "w2")
        return dict(VALID_MANIFEST)

    monkeypatch.setattr(intent_stage_module, "parse_intent", stalled_intent)
    worker = Worker(worker_id="w1", session_factory=get_session_factory())
    assert worker.process_once() is True

    assert _locked_by(run.id) == "w2"
