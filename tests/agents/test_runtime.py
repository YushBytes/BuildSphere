"""Agent Runtime through Boom: execution, limits, tools, metering, approvals, recovery, fencing, cancellation."""

import threading

import pytest
from sqlalchemy import select

from src.agents.engine import AgentRuntime, operation_hash
from src.agents.models import AgentAction, AgentApproval, AgentExecution
from src.agents.store import ExecutionStore
from src.boom.engine import Registry, TaskCancelled
from src.boom.engine import service as engine
from src.boom.engine.models import Task, WorkflowEvent, WorkflowRun
from src.llm import LLMConfigurationError, LLMTimeoutError
from src.platform.artifacts.models import Artifact
from src.platform.database import get_session_factory
from src.platform.usage.models import UsageLedgerEntry
from src.workflows.agents import AgentTaskHandler, agent_execution_workflow
from tests.workflow_support import Clock, run_until_settled

from .conftest import STATE, ScriptedAgentLLM, call, final, make_agent, make_agents, submit


def _execution(db, run) -> AgentExecution:
    db.expire_all()
    return db.execute(select(AgentExecution).where(AgentExecution.run_id == run.id)).scalar_one()


def _actions(db, execution):
    db.expire_all()
    return list(
        db.execute(
            select(AgentAction).where(AgentAction.execution_id == execution.id).order_by(AgentAction.seq)
        ).scalars()
    )


def _task(db, run) -> Task:
    db.expire_all()
    return db.execute(select(Task).where(Task.run_id == run.id)).scalar_one()


def _events(db, run):
    db.expire_all()
    return [(e.seq, e.event_type) for e in db.query(WorkflowEvent).filter_by(run_id=run.id).order_by(WorkflowEvent.seq)]


def _ledger(db, run):
    db.expire_all()
    return db.query(UsageLedgerEntry).filter_by(run_id=run.id).all()


# ── Execution ───────────────────────────────────────────────────────────────


def test_a_valid_execution_runs_through_boom_and_records_everything(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.echo", text="hi"), final(answer="done")]
    run = submit(db, boom, project, user)
    assert run_until_settled(boom, run.id) == "completed"
    ex = _execution(db, run)
    assert (ex.status, ex.output, ex.completion_reason, ex.steps_used) == (
        "succeeded",
        {"answer": "done"},
        "final_answer",
        2,
    )
    actions = _actions(db, ex)
    assert [(a.kind, a.tool_ref, a.status) for a in actions] == [
        ("tool_call", "test.echo@1", "executed"),
        ("final", None, "accepted"),
    ]
    assert actions[0].observation == {"echoed": "hi", "project_id": project.id}
    artifact = db.get(Artifact, ex.result_artifact_id)
    assert artifact.artifact_type == "agent_result" and artifact.task_id == _task(db, run).id
    ledger = _ledger(db, run)
    assert len(ledger) == 2 and {e.status for e in ledger} == {"settled"}  # one metered attempt per model step
    events = _events(db, run)
    assert [s for s, _ in events] == list(range(1, len(events) + 1))
    names = [e for _, e in events]
    for expected in ("AGENT_STARTED", "AGENT_TOOL_AUTHORIZED", "AGENT_TOOL_EXECUTED", "AGENT_COMPLETED"):
        assert expected in names
    assert names.index("AGENT_STARTED") < names.index("AGENT_TOOL_EXECUTED") < names.index("AGENT_COMPLETED")


def test_invalid_responses_are_fed_back_then_bounded(db, boom, llm, project, user):
    llm.scripts["test_agent"] = ["not json", final(answer="ok")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    assert _execution(db, run).status == "succeeded"
    assert "INVALID_RESPONSE" in llm.prompts[1]  # the model saw why

    llm2 = ScriptedAgentLLM({"test_agent": ["nope", '{"action": "dance"}']})
    run2 = _with_llm(db, project, user, llm2)
    assert _execution(db, run2).status == "failed" and _execution(db, run2).error_code == "INVALID_MODEL_OUTPUT"


def _with_llm(db, project, user, llm, agents=None, clock=None):
    registry = Registry()
    registry.register_handler(AgentTaskHandler(agents or make_agents(), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    run = submit(db, registry, project, user)
    run_until_settled(registry, run.id, clock=clock)
    return run


def test_invalid_final_output_is_rejected_and_fed_back(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [final(wrong="x"), final(answer="fixed")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    actions = _actions(db, _execution(db, run))
    assert [a.status for a in actions] == ["invalid", "accepted"] and actions[0].error_code == "OUTPUT_INVALID"


def test_max_steps_are_enforced(db, project, user):
    llm = ScriptedAgentLLM({"test_agent": [call("test.echo", text="again")]})
    run = _with_llm(db, project, user, llm, agents=make_agents(make_agent(agent_id="tiny", max_steps=2)))
    run2 = None
    registry = Registry()
    agents = make_agents()
    llm2 = ScriptedAgentLLM({"test_agent": [call("test.echo", text="loop")]})
    registry.register_handler(AgentTaskHandler(agents, lambda: llm2, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    run2 = submit(db, registry, project, user)
    run_until_settled(registry, run2.id)
    ex = _execution(db, run2)
    assert ex.status == "failed" and ex.error_code == "MAX_STEPS_EXCEEDED" and ex.steps_used == 6
    assert len(llm2.calls) == 6
    assert run is not None


def test_the_agent_timeout_is_enforced(db, project, user):
    slow_agent = make_agent(agent_id="slow_agent", timeout_seconds=1)
    llm = ScriptedAgentLLM({"slow_agent": [call("test.sleepy"), final(answer="late")]})
    registry = Registry()
    registry.register_handler(AgentTaskHandler(make_agents(slow_agent), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    run = submit(db, registry, project, user, agent_id="slow_agent")
    run_until_settled(registry, run.id)
    ex = _execution(db, run)
    assert ex.status == "failed" and ex.error_code == "AGENT_TIMEOUT"


# ── Tools ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "step,status,code",
    [
        (call("test.nonexistent"), "denied", "TOOL_UNKNOWN"),
        (call("project.get_metadata"), "denied", "TOOL_UNKNOWN"),  # registered elsewhere, not in this registry
        (call("test.echo", wrong=1), "denied", "TOOL_INPUT_INVALID"),
        (call("test.spec_only"), "denied", "TOOL_NOT_PERMITTED_FOR_TASK"),  # no snapshot bound: narrowed away
        (call("test.slow"), "failed", "TOOL_TIMEOUT"),
        (call("test.bad_output"), "failed", "TOOL_OUTPUT_INVALID"),
        (call("test.failing"), "failed", "TOOL_SAID_NO"),
        (call("test.crashing"), "failed", "TOOL_ERROR"),
    ],
)
def test_tool_outcomes_are_recorded_and_fed_back(db, boom, llm, project, user, step, status, code):
    llm.scripts["test_agent"] = [step, final(answer="after")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    ex = _execution(db, run)
    first = _actions(db, ex)[0]
    assert (first.status, first.error_code) == (status, code) and ex.status == "succeeded"
    assert code in llm.prompts[1]
    assert "internal secret detail" not in str(first.observation) and "internal secret detail" not in llm.prompts[1]


def test_tools_outside_the_agent_definition_are_refused(db, project, user):
    narrow = make_agent(
        agent_id="narrow",
        tools=("test.echo@1",),
        permissions=frozenset(
            {__import__("src.agents.contracts", fromlist=["Permission"]).Permission.READ_PROJECT_METADATA}
        ),
    )
    llm = ScriptedAgentLLM({"narrow": [call("test.failing"), final(answer="x")]})
    registry = Registry()
    registry.register_handler(AgentTaskHandler(make_agents(narrow), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    run = submit(db, registry, project, user, agent_id="narrow")
    run_until_settled(registry, run.id)
    assert _actions(db, _execution(db, run))[0].error_code == "TOOL_NOT_ALLOWED"


# ── Provider failures and metering ──────────────────────────────────────────


def test_retryable_provider_failures_are_retried_by_boom_and_every_attempt_is_metered(db, project, user):
    llm = ScriptedAgentLLM({"test_agent": [LLMTimeoutError("slow")]})
    run = _with_llm(db, project, user, llm)
    task = _task(db, run)
    assert (task.status, task.error_code, task.attempt_count) == ("failed", "PROVIDER_TIMEOUT", 3)
    ledger = _ledger(db, run)
    assert len(ledger) == 3 and {e.outcome for e in ledger} == {"failed"} and all(e.usage_estimated for e in ledger)


def test_non_retryable_provider_failures_fail_once_without_leaking(db, project, user):
    llm = ScriptedAgentLLM({"test_agent": [LLMConfigurationError("GEMINI_API_KEY=abc is wrong")]})
    run = _with_llm(db, project, user, llm)
    ex, task = _execution(db, run), _task(db, run)
    assert (ex.status, ex.error_code, task.attempt_count) == ("failed", "PROVIDER_CONFIGURATION", 1)
    assert "GEMINI" not in (ex.error_message or "") and "GEMINI" not in str(_events(db, run))


def test_a_crash_mid_execution_resumes_without_repeating_completed_steps(db, project, user):
    llm = ScriptedAgentLLM({"test_agent": [call("test.mutate"), final(answer="x")]})
    seen = {"n": 0}

    def flaky(prompt):
        seen["n"] += 1
        if seen["n"] == 1:
            raise LLMTimeoutError("transient")
        return final(answer="resumed")

    llm.scripts["test_agent"] = [call("test.echo", text="one"), flaky]
    run = _with_llm(db, project, user, llm)
    ex = _execution(db, run)
    assert ex.status == "succeeded" and ex.output == {"answer": "resumed"}
    assert llm.calls == [("test_agent", 1), ("test_agent", 2), ("test_agent", 2)]  # step 1 was not re-run
    assert [a.tool_ref for a in _actions(db, ex) if a.kind == "tool_call"] == ["test.echo@1"]


def test_budget_exhaustion_blocks_calls_and_metering_errors_fail_closed(db, project, user, monkeypatch):
    from src import config as config_module
    from src.platform.usage import service as usage

    monkeypatch.setenv("LLM_BUDGET_POLICY", "enforce")
    config_module.get_settings.cache_clear()
    try:
        llm = ScriptedAgentLLM({"test_agent": [final(answer="never")]})
        run = _with_llm(db, project, user, llm)
        assert _execution(db, run).error_code == "NO_BUDGET_CONFIGURED" and llm.calls == []
        usage.upsert_budget(
            db,
            organization_id=project.organization_id,
            scope_type="organization",
            scope_id=project.organization_id,
            period="month",
            limit_requests=1,
            limit_tokens=None,
            limit_cost_micros=None,
            enabled=True,
            actor_id=user.id,
        )
        llm2 = ScriptedAgentLLM({"test_agent": [call("test.echo", text="a"), final(answer="b")]})
        run2 = _with_llm(db, project, user, llm2)
        assert _execution(db, run2).error_code == "BUDGET_EXHAUSTED" and len(llm2.calls) == 1

        def broken(self, session):
            raise RuntimeError("ledger down")

        monkeypatch.setattr(usage.LedgerMeter, "_applicable", broken)
        llm3 = ScriptedAgentLLM()
        run3 = _with_llm(db, project, user, llm3)
        assert _execution(db, run3).error_code == "RESERVATION_UNAVAILABLE" and llm3.calls == []
    finally:
        config_module.get_settings.cache_clear()


def test_the_agent_token_budget_caps_reservations(db, project, user):
    capped = make_agent(agent_id="capped", max_total_tokens=5000)
    llm = ScriptedAgentLLM({"capped": [call("test.echo", text="x")]})
    registry = Registry()
    registry.register_handler(AgentTaskHandler(make_agents(capped), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    run = submit(db, registry, project, user, agent_id="capped")
    run_until_settled(registry, run.id)
    # The output cap alone (4096) plus the prompt exceeds 5000 on the second step at the latest.
    assert _execution(db, run).error_code == "TASK_TOKEN_CAP"


# ── Approvals ───────────────────────────────────────────────────────────────


def _approval(db, ex) -> AgentApproval:
    db.expire_all()
    return db.execute(select(AgentApproval).where(AgentApproval.execution_id == ex.id)).scalar_one()


def _decide(db, boom, approval, status):
    db.execute(AgentApproval.__table__.update().where(AgentApproval.id == approval.id).values(status=status))
    db.commit()
    engine.release_suspended(db, boom, approval.run_id, approval.task_id, actor="user:test")


def test_a_sensitive_tool_waits_for_approval_and_runs_only_once_approved(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.mutate"), final(answer="done")]
    run = submit(db, boom, project, user)
    assert run_until_settled(boom, run.id) == "waiting_approval"
    ex = _execution(db, run)
    assert ex.status == "awaiting_approval" and STATE.mutations == 0
    task = _task(db, run)
    assert task.status == "waiting_approval" and task.lease_owner is None
    approval = _approval(db, ex)
    action = _actions(db, ex)[0]
    assert approval.operation_sha256 == operation_hash(ex.id, action.seq, "test.mutate@1", action.input)
    # Another worker finds nothing to do while it waits.
    from src.boom.engine.worker import TaskWorker

    assert not TaskWorker(boom, get_session_factory(), worker_id="idle").run_once()
    _decide(db, boom, approval, "approved")
    assert run_until_settled(boom, run.id) == "completed"  # a fresh worker: approval survives restarts
    assert STATE.mutations == 1 and _execution(db, run).status == "succeeded"
    assert [a.status for a in _actions(db, ex)] == ["executed", "accepted"]


def test_a_rejected_operation_never_runs(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.mutate"), final(answer="without it")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    ex = _execution(db, run)
    _decide(db, boom, _approval(db, ex), "rejected")
    run_until_settled(boom, run.id)
    assert STATE.mutations == 0 and _execution(db, run).status == "succeeded"
    assert _actions(db, ex)[0].error_code == "APPROVAL_REJECTED" and "APPROVAL_REJECTED" in llm.prompts[-1]


def test_an_approval_does_not_authorize_a_modified_operation(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.mutate"), final(answer="x")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    ex = _execution(db, run)
    approval = _approval(db, ex)
    action = _actions(db, ex)[0]
    db.execute(AgentAction.__table__.update().where(AgentAction.id == action.id).values(input={"tampered": True}))
    db.commit()
    _decide(db, boom, approval, "approved")
    run_until_settled(boom, run.id)
    assert STATE.mutations == 0 and _actions(db, ex)[0].error_code == "APPROVAL_MISMATCH"


def test_an_expired_approval_is_treated_as_rejected(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.mutate"), final(answer="x")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    ex = _execution(db, run)
    approval = _approval(db, ex)
    from datetime import UTC, datetime, timedelta

    db.execute(
        AgentApproval.__table__.update()
        .where(AgentApproval.id == approval.id)
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()
    engine.release_suspended(db, boom, run.id, approval.task_id, actor="user:test")  # e.g. a spurious wake
    run_until_settled(boom, run.id)
    assert STATE.mutations == 0 and _actions(db, ex)[0].error_code == "APPROVAL_EXPIRED"
    assert _approval(db, ex).status == "expired"


def test_cancelling_while_awaiting_approval(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.mutate")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    engine.cancel_run(db, boom, run.id, actor="user:test")
    assert _task(db, run).status == "cancelled" and STATE.mutations == 0


# ── Cancellation, fencing, idempotency, concurrency ─────────────────────────


def test_cancellation_stops_further_model_calls(db, project, user):
    holder = {}

    def cancel_now(prompt):
        s = get_session_factory()()
        engine.cancel_run(s, holder["registry"], holder["run"], actor="user:test")
        s.close()
        return call("test.echo", text="after cancel")

    llm = ScriptedAgentLLM({"test_agent": [cancel_now, final(answer="never")]})
    registry = Registry()
    registry.register_handler(AgentTaskHandler(make_agents(), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    holder["registry"] = registry
    run = submit(db, registry, project, user)
    holder["run"] = run.id
    # The worker observes cancellation on its next heartbeat or check; drive it to the end.
    run_until_settled(registry, run.id)
    db.refresh(db.get(WorkflowRun, run.id))
    assert _task(db, run).status == "cancelled"
    assert len(llm.calls) == 1


def test_a_stale_worker_cannot_commit_agent_state(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [call("test.echo", text="stale"), final(answer="x")]
    run = submit(db, boom, project, user)
    clock = Clock()
    s1 = get_session_factory()()
    claim = engine.claim_next(s1, boom, worker_id="old", lease_seconds=30, now=clock())
    engine.start(s1, claim, now=clock())
    ctx = engine.build_context(s1, claim, clock)
    clock.advance(31)
    s2 = get_session_factory()()
    assert engine.claim_next(s2, boom, worker_id="new", lease_seconds=30, now=clock()) is not None
    s2.close()
    handler = boom.get_handler("agent.execute", 1)
    with pytest.raises(TaskCancelled):
        handler.run(ctx)
    s1.close()
    assert _actions(db, _execution(db, run)) == []  # nothing the stale worker did was committed


def test_a_finished_execution_returns_its_stored_result_without_new_calls(db, boom, llm, project, user):
    llm.scripts["test_agent"] = [final(answer="once")]
    run = submit(db, boom, project, user)
    run_until_settled(boom, run.id)
    ex = _execution(db, run)
    calls = len(llm.calls)
    runtime = AgentRuntime(
        make_agents().tools, ExecutionStore(lambda: get_session_factory()()), lambda: get_session_factory()()
    )
    from src.agents.context import build_context

    ctx = build_context(
        make_agent(),
        tool_permissions={},
        execution_id=ex.id,
        run_id=run.id,
        task_id="t",
        organization_id=project.organization_id,
        project_id=project.id,
        attempt_number=9,
        fencing_token=0,
        created_by=None,
        validated_input={},
        snapshot=None,
        artifact_ids=frozenset(),
        deadline_at=None,
        should_stop=lambda: False,
    )
    assert runtime.execute(make_agent(), ctx, llm).output == {"answer": "once"} and len(llm.calls) == calls


def test_concurrent_workers_execute_each_agent_task_exactly_once(db, project, user):
    llm = ScriptedAgentLLM({"test_agent": [call("test.echo", text="c"), final(answer="ok")]})
    registry = Registry()
    registry.register_handler(AgentTaskHandler(make_agents(), lambda: llm, lambda: get_session_factory()()))
    registry.register_workflow(agent_execution_workflow())
    runs = [submit(db, registry, project, user) for _ in range(6)]
    from src.boom.engine.worker import TaskWorker

    def work(n):
        w = TaskWorker(registry, get_session_factory(), worker_id=f"w{n}", lease_seconds=60)
        for _ in range(40):
            if not w.run_once():
                break

    threads = [threading.Thread(target=work, args=(n,)) for n in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    for run in runs:
        ex = _execution(db, run)
        assert ex.status == "succeeded" and [a.seq for a in _actions(db, ex)] == [1, 2]
        assert len(_ledger(db, run)) == 2
    assert len(llm.calls) == 12
