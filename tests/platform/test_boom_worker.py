"""Tests for the database-backed queue (src/boom/queue/db_queue.py) and the worker."""
from datetime import datetime, timedelta, timezone

import src.boom.stages.generate_stage as generate_stage_module
import src.boom.stages.intent_stage as intent_stage_module
from src.boom.models.enums import BoomRunStatus
from src.boom.queue import DatabaseQueue
from src.boom.repositories import runs as runs_repo
from src.boom.services import runs_service
from src.boom.workers.worker import Worker
from src.platform.services.plugins import sync_registry

VALID_MANIFEST = {
    "business_type": "gym", "business_name": "IronWorks", "plugins": ["google_auth"],
    "db_tables": [], "ui_components": [], "api_routes": [], "env_vars": [],
}


def _patch_happy_path(monkeypatch):
    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))
    monkeypatch.setattr(generate_stage_module, "generate_project", lambda manifest, tags, **kwargs: {"files_generated": 0})


# ── DatabaseQueue claim semantics ────────────────────────────────────────
def test_claim_next_returns_none_when_nothing_claimable(db):
    queue = DatabaseQueue()
    assert queue.claim_next(db, worker_id="w1") is None


def test_claim_next_claims_oldest_first_and_locks_it(db, project, user):
    sync_registry(db)
    run1, _ = runs_service.create_run(db, project=project, description="first", actor=user)
    run2, _ = runs_service.create_run(db, project=project, description="second", actor=user)

    queue = DatabaseQueue()
    claimed = queue.claim_next(db, worker_id="w1")
    assert claimed.id == run1.id
    assert claimed.locked_by == "w1"

    # run1 is locked — a second worker claims the next claimable run (run2), not run1.
    second_claim = queue.claim_next(db, worker_id="w2")
    assert second_claim is not None
    assert second_claim.id == run2.id


def test_claim_next_reclaims_stale_lock(db, project, user):
    sync_registry(db)
    run, _ = runs_service.create_run(db, project=project, description="x", actor=user)

    stale_time = datetime.now(timezone.utc) - timedelta(seconds=999)
    run.locked_by = "dead-worker"
    run.locked_at = stale_time
    db.commit()

    queue = DatabaseQueue(stale_after_seconds=120)
    claimed = queue.claim_next(db, worker_id="new-worker")
    assert claimed is not None
    assert claimed.id == run.id
    assert claimed.locked_by == "new-worker"


def test_claim_next_respects_retry_backoff(db, project, user):
    sync_registry(db)
    run, _ = runs_service.create_run(db, project=project, description="x", actor=user)
    run.next_wake_at = datetime.now(timezone.utc) + timedelta(seconds=999)
    db.commit()

    queue = DatabaseQueue()
    assert queue.claim_next(db, worker_id="w1") is None


def test_claim_next_skips_terminal_runs(db, project, user):
    sync_registry(db)
    run, _ = runs_service.create_run(db, project=project, description="x", actor=user)
    run.status = BoomRunStatus.DONE
    db.commit()

    queue = DatabaseQueue()
    assert queue.claim_next(db, worker_id="w1") is None


# ── Worker ────────────────────────────────────────────────────────────────
def test_worker_process_once_drives_run_to_completion(db, project, user, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    run, _ = runs_service.create_run(db, project=project, description="a gym app", actor=user)

    worker = Worker(session_factory=lambda: db)
    did_work = worker.process_once()

    assert did_work is True
    # worker.process_once() closes its own session when it's done (real
    # production behavior); re-fetch through the still-usable `db` handle
    # rather than refresh()ing the now-expunged `run` instance.
    completed = runs_repo.get_by_id(db, run.id)
    assert completed.status == BoomRunStatus.DONE
    assert completed.locked_by is None  # lock released after completion


def test_worker_process_once_returns_false_when_queue_empty(db):
    worker = Worker(session_factory=lambda: db)
    assert worker.process_once() is False


def test_worker_run_forever_stops_after_max_iterations(db, project, user, monkeypatch):
    sync_registry(db)
    _patch_happy_path(monkeypatch)
    runs_service.create_run(db, project=project, description="a gym app", actor=user)

    worker = Worker(session_factory=lambda: db)
    worker.run_forever(poll_interval=0, max_iterations=3)  # should not hang


def test_cancelling_a_run_in_retry_backoff_takes_effect_immediately(db, project, user, monkeypatch):
    from src.boom.exceptions import StageExecutionError
    from src.boom.models.enums import StageName, StageStatus
    from src.boom.repositories import stages as stages_repo

    sync_registry(db)

    def transient_failure(description):
        raise StageExecutionError("provider timeout", retryable=True)

    monkeypatch.setattr(intent_stage_module, "parse_intent", transient_failure)
    run, _ = runs_service.create_run(db, project=project, description="a gym app", actor=user)
    worker = Worker(worker_id="w1")
    assert worker.process_once() is True  # first attempt fails -> stage waits on backoff

    db.refresh(run)
    assert run.next_wake_at is not None and run.status == BoomRunStatus.PLANNING
    assert DatabaseQueue().claim_next(db, worker_id="probe") is None  # not claimable during backoff

    runs_service.request_cancellation(db, run=run, project=project, actor=user)
    assert worker.process_once() is True  # claimable right away, no waiting for the backoff

    db.refresh(run)
    assert run.status == BoomRunStatus.CANCELLED
    intent = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent.status == StageStatus.CANCELLED
