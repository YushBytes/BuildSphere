"""Boom task engine: graph validation, scheduling, leases, fencing, retries, deadlines, cancellation, resume."""

import threading

import pytest

from src.boom.engine import (
    InvalidWorkflow,
    Registry,
    RunConflict,
    TaskCancelled,
    TaskOutcome,
    TaskSpec,
    WorkflowDefinition,
    states,
)
from src.boom.engine import service as svc
from src.boom.engine.models import Task, TaskAttempt, WorkflowEvent, WorkflowRun
from src.platform.database import get_session_factory

from .conftest import Gate, ScriptedHandler, diamond, drain


def _run(db, registry, project, user, workflow="test.diamond", **kwargs):
    run, created = svc.create_run(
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


def _events(db, run):
    db.expire_all()
    return [
        (e.seq, e.event_type)
        for e in db.query(WorkflowEvent).filter(WorkflowEvent.run_id == run.id).order_by(WorkflowEvent.seq)
    ]


# ── Registry validation ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "tasks,message",
    [
        ((), "at least one task"),
        ((TaskSpec("a", "test.step"), TaskSpec("a", "test.step")), "unique"),
        ((TaskSpec("a", "test.step", depends_on=(("zz", "succeeded"),)),), "unknown task"),
        ((TaskSpec("a", "test.step", depends_on=(("a", "succeeded"),)),), "itself"),
        (
            (
                TaskSpec("a", "test.step", depends_on=(("b", "succeeded"),)),
                TaskSpec("b", "test.step", depends_on=(("a", "succeeded"),)),
            ),
            "cycle",
        ),
        ((TaskSpec("a", "test.step", depends_on=(("b", "whenever"),)), TaskSpec("b", "test.step")), "condition"),
        ((TaskSpec("a", "test.step", max_attempts=0),), "positive"),
    ],
)
def test_invalid_workflows_are_rejected(handler, tasks, message):
    reg = Registry()
    reg.register_handler(handler)
    with pytest.raises(InvalidWorkflow, match=message):
        reg.register_workflow(WorkflowDefinition("bad", 1, tasks))


def test_unregistered_handlers_are_rejected(handler):
    reg = Registry()
    reg.register_handler(handler)
    with pytest.raises(KeyError):
        reg.register_workflow(WorkflowDefinition("bad", 1, (TaskSpec("a", "os.system"),)))


def test_illegal_task_transitions_raise():
    class T:
        key, status = "t", states.SUCCEEDED

    with pytest.raises(states.IllegalTransition):
        states.transition_task(T(), states.RUNNING)


# ── Creation and execution ───────────────────────────────────────────────────


def test_run_creation_builds_the_graph_and_readies_roots(db, registry, project, user):
    run = _run(db, registry, project, user)
    tasks = _tasks(db, run)
    assert {k: t.status for k, t in tasks.items()} == {"a": "ready", "b": "pending", "c": "pending", "d": "pending"}
    assert run.status == states.RUN_PENDING
    assert [e[1] for e in _events(db, run)] == ["RUN_CREATED", "TASK_READY"]


def test_diamond_executes_in_dependency_order_with_gapless_events(db, registry, handler, project, user, make_worker):
    run = _run(db, registry, project, user)
    drain(make_worker())
    tasks = _tasks(db, run)
    assert all(t.status == "succeeded" for t in tasks.values())
    order = [k for k, _ in handler.calls]
    assert order[0] == "a" and order[-1] == "d" and set(order[1:3]) == {"b", "c"}
    assert tasks["d"].result == {"key": "d", "deps": ["b", "c"]}
    db.refresh(run)
    assert run.status == states.RUN_COMPLETED and run.completed_at is not None
    seqs = [s for s, _ in _events(db, run)]
    assert seqs == list(range(1, len(seqs) + 1))
    assert _events(db, run)[-1][1] == "RUN_COMPLETED"


def test_skipped_dependency_respects_the_condition(db, registry, handler, project, user, make_worker):
    reg = Registry()
    reg.register_handler(handler)
    reg.register_workflow(
        WorkflowDefinition(
            "cond",
            1,
            (
                TaskSpec("a", "test.step"),
                TaskSpec("needs_success", "test.step", depends_on=(("a", "succeeded"),)),
                TaskSpec("needs_completion", "test.step", depends_on=(("a", "completed"),)),
            ),
        )
    )
    handler.script["a"] = ["skip"]
    run = _run(db, reg, project, user, workflow="cond")
    from src.boom.engine.worker import TaskWorker

    drain(TaskWorker(reg, get_session_factory(), worker_id="w1", lease_seconds=30, clock=make_worker().clock))
    tasks = _tasks(db, run)
    assert (tasks["a"].status, tasks["needs_success"].status, tasks["needs_completion"].status) == (
        "skipped",
        "skipped",
        "succeeded",
    )
    assert tasks["needs_success"].error_code == "UPSTREAM_SKIPPED"


def test_fatal_failure_cancels_dependents_and_fails_the_run(db, registry, handler, project, user, make_worker):
    handler.script["b"] = ["fatal"]
    run = _run(db, registry, project, user)
    drain(make_worker())
    tasks = _tasks(db, run)
    assert tasks["b"].status == "failed" and tasks["b"].error_code == "FATAL"
    assert tasks["d"].status == "cancelled" and tasks["d"].error_code == "UPSTREAM_FAILED"
    assert tasks["c"].status == "succeeded"
    db.refresh(run)
    assert run.status == states.RUN_FAILED and run.error_code == "FATAL"


def test_unexpected_exceptions_fail_without_leaking_details(db, registry, handler, project, user, make_worker):
    handler.script["a"] = ["boom"]
    run = _run(db, registry, project, user)
    drain(make_worker())
    task = _tasks(db, run)["a"]
    assert task.error_code == "HANDLER_ERROR" and "secret internal detail" not in (task.error_message or "")


# ── Retries and deadlines ────────────────────────────────────────────────────


def test_retryable_failures_back_off_with_jitter_then_succeed(db, registry, handler, project, user, make_worker, clock):
    handler.script["a"] = ["retry", "retry", "ok"]
    run = _run(db, registry, project, user)
    worker = make_worker()
    for expected_attempt in (1, 2):
        assert worker.run_once()
        task = _tasks(db, run)["a"]
        assert task.status == "retry_wait" and task.attempt_count == expected_attempt
        wait = (svc.aware(task.next_attempt_at) - clock()).total_seconds()
        base = 2.0 * 2 ** (expected_attempt - 1)
        assert base / 2 <= wait <= base
        assert not worker.run_once()  # not due yet
        clock.advance(wait + 0.01)
    drain(worker)
    task = _tasks(db, run)["a"]
    assert task.status == "succeeded"
    assert [
        a.status for a in db.query(TaskAttempt).filter_by(task_id=task.id).order_by(TaskAttempt.attempt_number)
    ] == ["failed", "failed", "succeeded"]


def test_retries_are_bounded(db, registry, handler, project, user, make_worker, clock):
    handler.script["a"] = ["retry"]
    run = _run(db, registry, project, user)
    worker = make_worker()
    for _ in range(10):
        worker.run_once()
        clock.advance(120)
    task = _tasks(db, run)["a"]
    assert task.status == "failed" and task.error_code == "TRANSIENT"
    assert task.error_message.startswith("retries exhausted after 3 attempts")
    assert len([c for c in handler.calls if c[0] == "a"]) == 3


def test_a_retry_that_would_pass_the_deadline_fails_instead(db, registry, handler, project, user, make_worker, clock):
    reg = Registry()
    reg.register_handler(handler)
    reg.register_workflow(
        WorkflowDefinition(
            "short",
            1,
            (TaskSpec("a", "test.step", total_timeout_seconds=3, retry_base_seconds=10, retry_cap_seconds=10),),
        )
    )
    handler.script["a"] = ["retry"]
    run = _run(db, reg, project, user, workflow="short")
    from src.boom.engine.worker import TaskWorker

    TaskWorker(reg, get_session_factory(), worker_id="w1", lease_seconds=30, clock=clock).run_once()
    task = _tasks(db, run)["a"]
    assert task.status == "failed" and task.error_code == "DEADLINE_EXCEEDED"


def test_claim_after_the_deadline_fails_the_task_without_running_it(
    db, registry, handler, project, user, make_worker, clock
):
    run = _run(db, registry, project, user)
    clock.advance(1801)
    make_worker().run_once()
    assert _tasks(db, run)["a"].error_code == "DEADLINE_EXCEEDED" and handler.calls == []


# ── Leases, fencing and crash recovery ───────────────────────────────────────


def test_expired_lease_is_recovered_and_the_stale_worker_is_fenced(db, registry, handler, project, user, clock):
    run = _run(db, registry, project, user)
    s1 = get_session_factory()()
    claim1 = svc.claim_next(s1, registry, worker_id="dead", lease_seconds=30, now=clock())
    assert svc.start(s1, claim1, now=clock())
    clock.advance(31)  # the first worker "crashed": its lease expired
    s2 = get_session_factory()()
    claim2 = svc.claim_next(s2, registry, worker_id="alive", lease_seconds=30, now=clock())
    assert claim2.task_id == claim1.task_id and claim2.fencing_token == claim1.fencing_token + 1
    # The stale worker comes back and tries to commit: rejected, nothing written.
    assert svc.complete(s1, registry, claim1, outcome=TaskOutcome.succeeded(stale=True), now=clock()) is None
    assert svc.complete(s2, registry, claim2, outcome=TaskOutcome.succeeded(fresh=True), now=clock()) == "succeeded"
    task = _tasks(db, run)["a"]
    assert task.result == {"fresh": True}
    attempts = db.query(TaskAttempt).filter_by(task_id=task.id).order_by(TaskAttempt.attempt_number).all()
    assert [(a.worker_id, a.status) for a in attempts] == [("dead", "lost"), ("alive", "succeeded")]
    assert "TASK_LEASE_EXPIRED" in [e for _, e in _events(db, run)]
    s1.close()
    s2.close()


def test_a_task_interrupted_on_every_attempt_fails_without_running_again(db, registry, handler, project, user, clock):
    run = _run(db, registry, project, user)
    for i in range(3):
        s = get_session_factory()()
        claim = svc.claim_next(s, registry, worker_id=f"crash{i}", lease_seconds=30, now=clock())
        assert claim is not None
        s.close()
        clock.advance(31)
    s = get_session_factory()()
    assert svc.claim_next(s, registry, worker_id="next", lease_seconds=30, now=clock()) is None
    s.close()
    task = _tasks(db, run)["a"]
    assert task.status == "failed" and task.error_code == "LEASE_EXPIRED_EXHAUSTED" and task.attempt_count == 3


def test_heartbeat_keeps_a_long_task_from_being_reclaimed(db, registry, handler, project, user):
    run = _run(db, registry, project, user)
    from src.boom.engine.worker import TaskWorker

    stolen = []

    def long_task(ctx):
        import time as _t

        _t.sleep(4.0)  # longer than the 3 s lease; heartbeats renew it every second
        s = get_session_factory()()
        stolen.append(svc.claim_next(s, registry, worker_id="thief", lease_seconds=3))
        s.close()
        return TaskOutcome.succeeded()

    handler.script["a"] = [long_task]
    TaskWorker(registry, get_session_factory(), worker_id="w1", lease_seconds=3).run_once()
    assert stolen == [None]
    assert _tasks(db, run)["a"].status == "succeeded"


# ── Cancellation ─────────────────────────────────────────────────────────────


def test_cancelling_cancels_queued_work_immediately(db, registry, project, user):
    run = _run(db, registry, project, user)
    run = svc.cancel_run(db, registry, run.id, actor="user:x")
    assert run.status == states.RUN_CANCELLED
    assert {t.status for t in _tasks(db, run).values()} == {"cancelled"}
    with pytest.raises(svc.InvalidRunState):
        svc.cancel_run(db, registry, run.id, actor="user:x")


def test_running_task_stops_cooperatively_on_cancellation(db, registry, handler, project, user):
    run = _run(db, registry, project, user)
    from src.boom.engine.worker import TaskWorker

    started = threading.Event()

    def cooperative(ctx):
        started.set()
        for _ in range(100):
            ctx.raise_if_cancelled()
            import time as _t

            _t.sleep(0.1)
        return TaskOutcome.succeeded()

    handler.script["a"] = [cooperative]
    worker = TaskWorker(registry, get_session_factory(), worker_id="w1", lease_seconds=3)
    thread = threading.Thread(target=worker.run_once)
    thread.start()
    assert started.wait(5)
    s = get_session_factory()()
    svc.cancel_run(s, registry, run.id, actor="user:x")
    assert {t.key: t.status for t in s.query(Task).filter_by(run_id=run.id)}["a"] == "cancel_requested"
    s.close()
    thread.join(10)
    tasks = _tasks(db, run)
    assert tasks["a"].status == "cancelled" and {tasks[k].status for k in "bcd"} == {"cancelled"}
    db.refresh(run)
    assert run.status == states.RUN_CANCELLED


def test_task_context_reports_cancellation():
    from src.boom.engine import TaskContext

    ctx = TaskContext(
        db=None,
        run_id="r",
        task_id="t",
        task_key="k",
        project_id="p",
        organization_id="o",
        created_by=None,
        attempt_number=1,
        fencing_token=1,
        input={},
        run_input={},
        dependency_results={},
        deadline_at=None,
    )
    ctx.raise_if_cancelled()
    ctx.cancelled.set()
    with pytest.raises(TaskCancelled):
        ctx.raise_if_cancelled()


# ── Resume, idempotency, gates ───────────────────────────────────────────────


def test_resume_reruns_only_failed_work(db, registry, handler, project, user, make_worker):
    handler.script["b"] = ["fatal", "ok"]
    run = _run(db, registry, project, user)
    drain(make_worker())
    db.refresh(run)
    assert run.status == states.RUN_FAILED
    calls_before = list(handler.calls)
    svc.resume_run(db, registry, run.id, actor="user:x")
    drain(make_worker())
    db.refresh(run)
    assert run.status == states.RUN_COMPLETED
    rerun = [k for k, _ in handler.calls[len(calls_before) :]]
    assert sorted(rerun) == ["b", "d"]  # a and c were not executed again
    with pytest.raises(svc.InvalidRunState):
        svc.resume_run(db, registry, run.id, actor="user:x")


def test_idempotency_key_returns_the_same_run_or_conflicts(db, registry, project, user):
    first, created = svc.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type="test.diamond",
        actor_id=user.id,
        idempotency_key="k1",
    )
    again, created_again = svc.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type="test.diamond",
        actor_id=user.id,
        idempotency_key="k1",
    )
    assert (created, created_again, again.id) == (True, False, first.id)
    with pytest.raises(RunConflict):
        svc.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type="test.diamond",
            actor_id=user.id,
            idempotency_key="k1",
            run_input={"different": True},
        )


@pytest.mark.parametrize(
    "gate,run_status,gate_status",
    [
        ("wait", states.RUN_WAITING_APPROVAL, "waiting_approval"),
        ("skip", states.RUN_COMPLETED, "skipped"),
        ("pass", states.RUN_COMPLETED, "succeeded"),
    ],
)
def test_gate_decisions(db, handler, project, user, make_worker, gate, run_status, gate_status):
    reg = Registry()
    reg.register_handler(handler)
    reg.register_handler(Gate())
    reg.register_workflow(
        WorkflowDefinition(
            "gated",
            1,
            (
                TaskSpec("work", "test.step"),
                TaskSpec("approval", "test.gate", depends_on=(("work", "succeeded"),)),
            ),
        )
    )
    run = _run(db, reg, project, user, workflow="gated", run_input={"gate": gate})
    from src.boom.engine.worker import TaskWorker

    drain(TaskWorker(reg, get_session_factory(), worker_id="w1", lease_seconds=30, clock=make_worker().clock))
    db.refresh(run)
    assert run.status == run_status and _tasks(db, run)["approval"].status == gate_status
    if gate == "wait":
        svc.resolve_gate(db, reg, run.id, "approval", approved=True, actor="user:x")
        db.refresh(run)
        assert run.status == states.RUN_COMPLETED


def test_rejected_gate_fails_the_run(db, handler, project, user, make_worker):
    reg = Registry()
    reg.register_handler(handler)
    reg.register_handler(Gate())
    reg.register_workflow(WorkflowDefinition("gated", 1, (TaskSpec("approval", "test.gate"),)))
    run = _run(db, reg, project, user, workflow="gated")
    svc.resolve_gate(db, reg, run.id, "approval", approved=False, actor="user:x")
    db.refresh(run)
    assert run.status == states.RUN_FAILED
    with pytest.raises(svc.InvalidRunState):
        svc.resolve_gate(db, reg, run.id, "approval", approved=True, actor="user:x")


# ── Events ───────────────────────────────────────────────────────────────────


def test_event_payloads_are_scrubbed_and_bounded(db, registry, project, user):
    run = _run(db, registry, project, user)
    run = svc.lock_run(db, run.id, svc.utcnow())
    e1 = svc.emit(db, run.id, "X", actor="t", payload={"api_key": "sk-1", "nested": {"token": "t", "ok": 1}})
    e2 = svc.emit(db, run.id, "Y", actor="t", payload={"blob": "x" * 10000})
    db.commit()
    assert e1.payload == {"api_key": "[redacted]", "nested": {"token": "[redacted]", "ok": 1}}
    assert e2.payload == {"truncated": True}


# ── Concurrency ──────────────────────────────────────────────────────────────


def test_concurrent_workers_never_claim_the_same_task_twice(db, project, user):
    handler = ScriptedHandler()
    reg = Registry()
    reg.register_handler(handler)
    reg.register_workflow(WorkflowDefinition("wide", 1, tuple(TaskSpec(f"t{i}", "test.step") for i in range(12))))
    runs = [_run(db, reg, project, user, workflow="wide") for _ in range(2)]
    from src.boom.engine.worker import TaskWorker

    def work(n):
        drain(TaskWorker(reg, get_session_factory(), worker_id=f"w{n}", lease_seconds=30), limit=100)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    db.expire_all()
    attempts = db.query(TaskAttempt).all()
    assert len(attempts) == 24 and len({a.task_id for a in attempts}) == 24  # each task exactly once
    assert len({a.worker_id for a in attempts}) > 1  # independent tasks spread across workers
    for run in runs:
        db.refresh(run)
        assert run.status == states.RUN_COMPLETED
        seqs = [s for s, _ in _events(db, run)]
        assert seqs == list(range(1, len(seqs) + 1))


def test_concurrent_event_writers_get_unique_gapless_sequences(db, registry, project, user):
    run = _run(db, registry, project, user)
    base = len(_events(db, run))

    def writer(n):
        s = get_session_factory()()
        for _ in range(10):
            svc.lock_run(s, run.id, svc.utcnow())
            svc.emit(s, run.id, "CONCURRENT", actor=f"t{n}")
            s.commit()
        s.close()

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    seqs = [s for s, _ in _events(db, run)]
    assert seqs == list(range(1, base + 41))
    db.refresh(db.get(WorkflowRun, run.id))


def test_diamond_definition_is_valid():
    reg = Registry()
    reg.register_handler(ScriptedHandler())
    reg.register_workflow(diamond())
    assert reg.get_workflow("test.diamond").version == 1


# ── Suspension (worker tasks waiting for a person) ───────────────────────────


def _suspend_once():
    from src.boom.engine import TaskSuspended

    calls = {"n": 0}

    def action(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TaskSuspended("waiting for approval of a tool call")
        return TaskOutcome.succeeded(resumed=True)

    return action


def test_a_suspended_task_frees_its_worker_and_resumes_when_released(db, registry, handler, project, user, make_worker):
    handler.script["a"] = [_suspend_once()]
    run = _run(db, registry, project, user)
    worker = make_worker()
    assert worker.run_once()
    task = _tasks(db, run)["a"]
    db.refresh(run)
    assert task.status == "waiting_approval" and task.lease_owner is None and run.status == "waiting_approval"
    assert not worker.run_once()  # nothing claimable: the suspended task occupies no worker
    with pytest.raises(svc.InvalidRunState):  # worker tasks are never "approved" as done
        svc.resolve_gate(db, registry, run.id, "a", approved=True, actor="user:x")
    svc.release_suspended(db, registry, run.id, task.id, actor="user:x")
    drain(worker)
    tasks = _tasks(db, run)
    assert tasks["a"].status == "succeeded" and tasks["a"].result == {"resumed": True}
    assert tasks["a"].max_attempts >= tasks["a"].attempt_count  # suspension did not consume the retry budget
    assert "TASK_SUSPENDED" in [e for _, e in _events(db, run)] and "TASK_RESUMED" in [e for _, e in _events(db, run)]
    with pytest.raises(svc.InvalidRunState):
        svc.release_suspended(db, registry, run.id, task.id, actor="user:x")


def test_a_suspended_task_can_be_cancelled(db, registry, handler, project, user, make_worker):
    handler.script["a"] = [_suspend_once()]
    run = _run(db, registry, project, user)
    make_worker().run_once()
    svc.cancel_run(db, registry, run.id, actor="user:x")
    assert _tasks(db, run)["a"].status == "cancelled"


def test_stale_claims_cannot_suspend_and_holds_lease_reports_ownership(db, registry, project, user, clock):
    from src.boom.engine import TaskSuspended

    run = _run(db, registry, project, user)
    s1 = get_session_factory()()
    claim = svc.claim_next(s1, registry, worker_id="w", lease_seconds=30, now=clock())
    svc.start(s1, claim, now=clock())
    assert svc.holds_lease(s1, run.id, claim.task_id, claim.fencing_token)
    s1.rollback()
    clock.advance(31)
    s2 = get_session_factory()()
    newer = svc.claim_next(s2, registry, worker_id="w2", lease_seconds=30, now=clock())
    assert not svc.holds_lease(s1, run.id, claim.task_id, claim.fencing_token)
    s1.rollback()
    assert svc.suspend(s1, registry, claim, TaskSuspended("x"), now=clock()) is False
    assert svc.holds_lease(s2, run.id, newer.task_id, newer.fencing_token)
    s2.rollback()
    s1.close()
    s2.close()


def test_a_decision_that_lands_before_the_suspension_resumes_immediately(
    db, registry, handler, project, user, make_worker
):
    from src.boom.engine import TaskSuspended

    calls = {"n": 0}

    def action(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TaskSuspended("approval", still_waiting=lambda session: False)  # already decided
        return TaskOutcome.succeeded()

    handler.script["a"] = [action]
    run = _run(db, registry, project, user)
    worker = make_worker()
    worker.run_once()
    assert _tasks(db, run)["a"].status == "ready"
    drain(worker)
    assert _tasks(db, run)["a"].status == "succeeded"
