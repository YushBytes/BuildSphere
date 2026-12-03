"""
End-to-end Boom orchestration tests: run creation -> executor -> stage
persistence -> events -> job sync -> retries -> cancellation -> crash
recovery. LLM/Figma/codegen are monkeypatched at the stage-module import
site (never a real Gemini/Figma call), per the fixed-secret pattern
tests/conftest.py already establishes.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

import src.boom.stages.figma_stage as figma_stage_module
import src.boom.stages.generate_stage as generate_stage_module
import src.boom.stages.intent_stage as intent_stage_module
from src.boom.events import EventType
from src.boom.exceptions import StageExecutionError
from src.boom.models.enums import BoomRunStatus, StageName, StageStatus
from src.boom.repositories import events as events_repo
from src.boom.repositories import stages as stages_repo
from src.boom.services import runs_service
from src.boom.workers.executor import RunExecutor
from src.platform.models import JobStatus
from src.platform.models.job import Job
from src.platform.services.plugins import sync_registry


VALID_MANIFEST = {
    "business_type": "gym", "business_name": "IronWorks", "plugins": ["google_auth"],
    "db_tables": ["users"], "ui_components": ["LoginButton"], "api_routes": ["/api/auth"],
    "env_vars": ["GOOGLE_CLIENT_ID"],
}
GENERATE_SUMMARY = {"business_name": "IronWorks", "files_generated": 3, "files": ["a", "b", "c"]}


class AdvancingClock:
    """A fake clock that jumps far enough forward each call to clear any retry backoff immediately."""

    def __init__(self, step_seconds: float = 1000.0):
        self.current = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.step = timedelta(seconds=step_seconds)

    def __call__(self) -> datetime:
        self.current += self.step
        return self.current


def _patch_happy_path(monkeypatch):
    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))
    monkeypatch.setattr(generate_stage_module, "generate_project", lambda manifest, tags, **kwargs: dict(GENERATE_SUMMARY))


@pytest.fixture()
def registered_plugins(db):
    sync_registry(db)


def _create_run(db, project, user, **kwargs):
    run, created = runs_service.create_run(db, project=project, description="a gym app", actor=user, **kwargs)
    assert created is True
    return run


# ── Happy path ───────────────────────────────────────────────────────────
def test_full_run_succeeds_and_persists_everything(db: Session, project, user, registered_plugins, monkeypatch):
    _patch_happy_path(monkeypatch)
    run = _create_run(db, project, user)

    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.DONE
    assert run.completed_at is not None
    assert run.result["intent"]["manifest"]["business_type"] == "gym"
    assert run.result["figma"] == {"skipped": True, "reason": "no_figma_input"}
    assert run.result["generate"]["summary"] == GENERATE_SUMMARY
    assert run.result["validate"]["status"] == "stubbed"
    assert run.result["validate"]["ready_for_phase_3"] is True
    assert run.plan["plugins"] == ["google_auth"]

    job = db.get(Job, run.job_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.result == run.result

    stages = {s.name: s for s in stages_repo.list_for_run(db, run.id)}
    assert stages[StageName.INTENT].status == StageStatus.SUCCEEDED
    assert stages[StageName.FIGMA].status == StageStatus.SKIPPED
    assert stages[StageName.GENERATE].status == StageStatus.SUCCEEDED
    assert stages[StageName.VALIDATE].status == StageStatus.SUCCEEDED
    for stage in stages.values():
        assert stage.attempt_count >= 1 if stage.name != StageName.FIGMA else stage.attempt_count == 1

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert event_types == [
        EventType.RUN_CREATED, EventType.PLAN_CREATED, EventType.RUN_STARTED,
        EventType.STAGE_QUEUED, EventType.STAGE_STARTED, EventType.STAGE_SUCCEEDED,  # intent
        EventType.PLAN_CREATED,  # post-intent plugin resolution
        EventType.STAGE_QUEUED, EventType.STAGE_STARTED, EventType.STAGE_SKIPPED,  # figma
        EventType.STAGE_QUEUED, EventType.STAGE_STARTED, EventType.STAGE_SUCCEEDED,  # generate
        EventType.STAGE_QUEUED, EventType.STAGE_STARTED, EventType.STAGE_SUCCEEDED,  # validate
        EventType.RUN_SUCCEEDED,
    ]


def test_figma_stage_runs_when_tags_supplied(db: Session, project, user, registered_plugins, monkeypatch):
    _patch_happy_path(monkeypatch)
    monkeypatch.setattr(
        figma_stage_module, "classify_figma_file",
        lambda tags: {"total_tags": len(tags), "components": [{"component": "X"}], "plugins_needed": []},
    )
    run = _create_run(db, project, user, figma_tags=["#PricingTier[Premium]"])

    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.DONE
    figma_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.FIGMA)
    assert figma_stage.status == StageStatus.SUCCEEDED
    assert figma_stage.output["total_tags"] == 1


# ── Retries ──────────────────────────────────────────────────────────────
def test_stage_retries_then_succeeds(db: Session, project, user, registered_plugins, monkeypatch):
    attempts = {"n": 0}

    def flaky_parse_intent(description):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ValueError("Gemini returned non-JSON output: garbage")
        return dict(VALID_MANIFEST)

    monkeypatch.setattr(intent_stage_module, "parse_intent", flaky_parse_intent)
    monkeypatch.setattr(generate_stage_module, "generate_project", lambda manifest, tags, **kwargs: dict(GENERATE_SUMMARY))

    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert attempts["n"] == 3
    assert run.status == BoomRunStatus.DONE

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.SUCCEEDED
    assert intent_stage.attempt_count == 3

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert event_types.count(EventType.STAGE_RETRYING) == 2


def test_stage_fails_permanently_after_max_attempts(db: Session, project, user, registered_plugins, monkeypatch):
    def always_fails(description):
        raise ValueError("Gemini returned non-JSON output: garbage")

    monkeypatch.setattr(intent_stage_module, "parse_intent", always_fails)

    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.FAILED
    assert run.error is not None

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.FAILED
    assert intent_stage.attempt_count == intent_stage.max_attempts == 3

    job = db.get(Job, run.job_id)
    assert job.status == JobStatus.FAILED
    assert job.error is not None

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert event_types.count(EventType.STAGE_RETRYING) == 2
    assert event_types[-2:] == [EventType.STAGE_FAILED, EventType.RUN_FAILED]
    # generate/validate never ran
    assert stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.GENERATE).status == StageStatus.PENDING


def test_non_retryable_error_fails_immediately(db: Session, project, user, registered_plugins, monkeypatch):
    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))

    def bad_generate(manifest, tags, **kwargs):
        raise StageExecutionError("misconfigured output directory", retryable=False)

    monkeypatch.setattr(generate_stage_module, "generate_project", bad_generate)

    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.FAILED
    generate_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.GENERATE)
    assert generate_stage.status == StageStatus.FAILED
    assert generate_stage.attempt_count == 1  # never retried


# ── Plan / dependency validation failure ───────────────────────────────
def test_unknown_plugin_fails_run_after_intent_stage(db: Session, project, user, registered_plugins, monkeypatch):
    bad_manifest = {**VALID_MANIFEST, "plugins": ["google_auth", "not_a_real_plugin"]}
    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(bad_manifest))

    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.FAILED
    assert "not_a_real_plugin" in run.error

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.SUCCEEDED  # the stage itself ran fine
    figma_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.FIGMA)
    assert figma_stage.status == StageStatus.PENDING  # never reached

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert event_types[-1] == EventType.RUN_FAILED


# ── Cancellation ─────────────────────────────────────────────────────────
def test_cancellation_before_any_stage_runs(db: Session, project, user, registered_plugins, monkeypatch):
    _patch_happy_path(monkeypatch)
    run = _create_run(db, project, user)
    runs_service.request_cancellation(db, run=run, project=project, actor=user)

    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.CANCELLED
    for stage in stages_repo.list_for_run(db, run.id):
        assert stage.status == StageStatus.CANCELLED

    job = db.get(Job, run.job_id)
    assert job.status == JobStatus.CANCELLED

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert EventType.RUN_CANCEL_REQUESTED in event_types
    assert event_types[-1] == EventType.RUN_CANCELLED


def test_cancellation_mid_run_stops_remaining_stages(db: Session, project, user, registered_plugins, monkeypatch):
    _patch_happy_path(monkeypatch)
    run = _create_run(db, project, user)

    executor = RunExecutor(clock=AdvancingClock())
    # Run only the intent stage's transition manually by stepping once, then cancel.
    stages = stages_repo.list_for_run(db, run.id)
    stages_by_name = {StageName(s.name): s for s in stages}
    executor._execute_stage(db, run, stages_by_name[StageName.INTENT], stages_by_name, recovered=False)

    runs_service.request_cancellation(db, run=run, project=project, actor=user)
    executor.run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.CANCELLED
    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.SUCCEEDED  # already-finished stage untouched
    figma_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.FIGMA)
    assert figma_stage.status == StageStatus.CANCELLED


def test_cannot_cancel_a_terminal_run(db: Session, project, user, registered_plugins, monkeypatch):
    _patch_happy_path(monkeypatch)
    from src.boom.exceptions import RunNotCancellableError

    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)
    db.refresh(run)
    assert run.status == BoomRunStatus.DONE

    with pytest.raises(RunNotCancellableError):
        runs_service.request_cancellation(db, run=run, project=project, actor=user)


# ── Crash recovery ───────────────────────────────────────────────────────
def test_crash_recovery_resumes_a_stage_left_running(db: Session, project, user, registered_plugins, monkeypatch):
    """
    Simulates a worker dying mid-stage: the stage row is left RUNNING with
    attempt_count already incremented (the durable checkpoint written just
    before the external call — see RunExecutor docstring). A fresh
    executor picking the run back up must resume it rather than getting
    stuck, emitting STAGE_RECOVERED, and must not double-count the
    interrupted attempt beyond max_attempts.
    """
    _patch_happy_path(monkeypatch)
    run = _create_run(db, project, user)

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    intent_stage.status = StageStatus.RUNNING
    intent_stage.attempt_count = 1
    intent_stage.started_at = datetime.now(timezone.utc)
    db.commit()

    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.DONE
    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.SUCCEEDED
    assert intent_stage.attempt_count == 2  # resumed attempt, not reset to 1

    event_types = [e.event_type for e in events_repo.list_for_run(db, run.id)]
    assert EventType.STAGE_RECOVERED in event_types


def test_crash_recovery_respects_max_attempts(db: Session, project, user, registered_plugins, monkeypatch):
    calls = []

    def must_not_run(description):
        calls.append(description)
        raise AssertionError("an exhausted stage must not be executed again")

    monkeypatch.setattr(intent_stage_module, "parse_intent", must_not_run)
    run = _create_run(db, project, user)

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    intent_stage.status = StageStatus.RUNNING
    intent_stage.attempt_count = intent_stage.max_attempts  # already exhausted before the crash
    db.commit()

    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.FAILED
    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert intent_stage.status == StageStatus.FAILED
    assert intent_stage.attempt_count == intent_stage.max_attempts  # never exceeded
    assert calls == []
    assert "interrupted on all" in intent_stage.error


def test_stage_that_kills_the_worker_is_bounded_by_max_attempts(
    db: Session, project, user, registered_plugins, monkeypatch
):
    """Simulates a stage that takes the worker process down (not a Python exception it can catch)."""
    class WorkerDied(BaseException):
        pass

    calls = []

    def kills_worker(description):
        calls.append(description)
        raise WorkerDied()

    monkeypatch.setattr(intent_stage_module, "parse_intent", kills_worker)
    run = _create_run(db, project, user)

    for _ in range(10):  # far more "worker restarts" than max_attempts
        db.refresh(run)
        if run.status == BoomRunStatus.FAILED:
            break
        try:
            RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)
        except WorkerDied:
            db.rollback()

    intent_stage = stages_repo.get_by_run_and_name(db, run_id=run.id, name=StageName.INTENT)
    assert run.status == BoomRunStatus.FAILED
    assert len(calls) == intent_stage.max_attempts
    assert intent_stage.attempt_count == intent_stage.max_attempts


# ── Idempotency ──────────────────────────────────────────────────────────
def test_create_run_same_idempotency_key_reuses_run(db: Session, project, user, registered_plugins):
    run1, created1 = runs_service.create_run(db, project=project, description="a gym app", actor=user, idempotency_key="key-1")
    run2, created2 = runs_service.create_run(db, project=project, description="a gym app", actor=user, idempotency_key="key-1")

    assert created1 is True
    assert created2 is False
    assert run1.id == run2.id
    assert len(runs_service.list_runs(db, project)) == 1


def test_create_run_different_idempotency_key_creates_new_run(db: Session, project, user, registered_plugins):
    run1, _ = runs_service.create_run(db, project=project, description="a gym app", actor=user, idempotency_key="key-1")
    run2, created2 = runs_service.create_run(db, project=project, description="a gym app", actor=user, idempotency_key="key-2")

    assert created2 is True
    assert run1.id != run2.id
    assert len(runs_service.list_runs(db, project)) == 2


def test_create_run_without_idempotency_key_always_creates_new_run(db: Session, project, user, registered_plugins):
    run1, created1 = runs_service.create_run(db, project=project, description="a gym app", actor=user)
    run2, created2 = runs_service.create_run(db, project=project, description="a gym app", actor=user)

    assert created1 is True
    assert created2 is True
    assert run1.id != run2.id


# ── Events never carry secrets ───────────────────────────────────────────
def test_emit_rejects_forbidden_payload_keys(db: Session, project, user, registered_plugins):
    from src.boom.events import emit

    run, _ = runs_service.create_run(db, project=project, description="a gym app", actor=user)
    with pytest.raises(ValueError):
        emit(db, run=run, event_type="TEST", payload={"api_key": "sk-should-never-be-here"})


# ── Generated output isolation ───────────────────────────────────────────
def test_generate_stage_writes_each_run_to_its_own_directory(db: Session, project, user, registered_plugins, monkeypatch):
    """Real generate_project (no stub): two runs with the same business name must not share output."""
    from pathlib import Path

    from src.boom.stages.generate_stage import output_name_for_run

    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))
    summaries = []
    for _ in range(2):
        run = _create_run(db, project, user)
        RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)
        db.refresh(run)
        assert run.status == BoomRunStatus.DONE
        summary = run.result["generate"]["summary"]
        assert Path(summary["output_dir"]).name == output_name_for_run(run.id)
        assert (Path(summary["output_dir"]) / "prisma" / "schema.prisma").exists()
        summaries.append(summary)

    assert summaries[0]["business_name"] == summaries[1]["business_name"]
    assert summaries[0]["output_dir"] != summaries[1]["output_dir"]


def test_generate_stage_unsafe_path_rejection_is_not_retried(db: Session, project, user, registered_plugins, monkeypatch):
    from src.security import UnsafePathError

    monkeypatch.setattr(intent_stage_module, "parse_intent", lambda description: dict(VALID_MANIFEST))
    calls = []

    def refuses(manifest, tags, **kwargs):
        calls.append(1)
        raise UnsafePathError("Path escapes its root directory: '../x'")

    monkeypatch.setattr(generate_stage_module, "generate_project", refuses)
    run = _create_run(db, project, user)
    RunExecutor(clock=AdvancingClock()).run_to_completion(db, run)

    db.refresh(run)
    assert run.status == BoomRunStatus.FAILED
    assert calls == [1]
