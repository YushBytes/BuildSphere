"""
Explicit task and run state machines. Every status change goes through
`transition_task` / run status derivation; illegal transitions raise.

Task lifecycle:

    pending ──> ready ──> claimed ──> running ──> succeeded
       │          │          │           ├──> retry_wait ──> claimed ...
       │          │          │           ├──> failed
       │          │          │           ├──> skipped
       │          │          │           └──> cancel_requested ──> cancelled
       │          │          └──(lease expired)──> claimed (recovery) / failed
       │          └──> waiting_approval (gate tasks) ──> succeeded / failed
       │                 running ──> waiting_approval (suspended worker task) ──> ready (released)
       └──> skipped / cancelled (upstream outcome, run cancellation)

Run statuses describe the workflow as a whole, independent of task types:
pending, running, waiting_approval, cancelling, completed, failed, cancelled.
"""

PENDING = "pending"
READY = "ready"
CLAIMED = "claimed"
RUNNING = "running"
RETRY_WAIT = "retry_wait"
WAITING_APPROVAL = "waiting_approval"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCEL_REQUESTED = "cancel_requested"
CANCELLED = "cancelled"
SKIPPED = "skipped"

TERMINAL = frozenset({SUCCEEDED, FAILED, CANCELLED, SKIPPED})
IN_FLIGHT = frozenset({CLAIMED, RUNNING, CANCEL_REQUESTED})

_TASK_TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING: frozenset({READY, WAITING_APPROVAL, SKIPPED, CANCELLED}),
    READY: frozenset({CLAIMED, SKIPPED, CANCELLED, FAILED}),
    CLAIMED: frozenset({RUNNING, CLAIMED, FAILED, CANCELLED, CANCEL_REQUESTED}),
    RUNNING: frozenset(
        {SUCCEEDED, FAILED, RETRY_WAIT, SKIPPED, CANCEL_REQUESTED, CANCELLED, CLAIMED, WAITING_APPROVAL}
    ),
    RETRY_WAIT: frozenset({CLAIMED, FAILED, CANCELLED}),
    WAITING_APPROVAL: frozenset({SUCCEEDED, FAILED, CANCELLED, READY}),  # READY: a suspended worker task released
    CANCEL_REQUESTED: frozenset({CANCELLED, CLAIMED, FAILED}),
    SUCCEEDED: frozenset(),
    FAILED: frozenset({PENDING}),  # only through an explicit resume
    CANCELLED: frozenset({PENDING}),  # only through an explicit resume
    SKIPPED: frozenset({PENDING}),  # only through an explicit resume
}

RUN_PENDING = "pending"
RUN_RUNNING = "running"
RUN_WAITING_APPROVAL = "waiting_approval"
RUN_CANCELLING = "cancelling"
RUN_COMPLETED = "completed"
RUN_FAILED = "failed"
RUN_CANCELLED = "cancelled"
RUN_TERMINAL = frozenset({RUN_COMPLETED, RUN_FAILED, RUN_CANCELLED})


class IllegalTransition(ValueError):
    pass


def can_transition(current: str, target: str) -> bool:
    return target in _TASK_TRANSITIONS.get(current, frozenset())


def transition_task(task, target: str) -> None:
    if not can_transition(task.status, target):
        raise IllegalTransition(f"task {task.key}: {task.status} -> {target} is not allowed")
    task.status = target


def derive_run_status(run, task_statuses: list[str]) -> str:
    """Overall run status from its tasks (and whether cancellation was requested)."""
    if run.cancel_requested_at is not None:
        return RUN_CANCELLED if all(s in TERMINAL for s in task_statuses) else RUN_CANCELLING
    if any(s == FAILED for s in task_statuses):
        return RUN_FAILED if not any(s in IN_FLIGHT for s in task_statuses) else RUN_RUNNING
    if all(s in TERMINAL for s in task_statuses):
        return RUN_COMPLETED
    active = {READY, CLAIMED, RUNNING, RETRY_WAIT, CANCEL_REQUESTED}
    if any(s == WAITING_APPROVAL for s in task_statuses) and not any(s in active for s in task_statuses):
        return RUN_WAITING_APPROVAL
    if run.started_at is None and all(s in (PENDING, READY) for s in task_statuses):
        return RUN_PENDING
    return RUN_RUNNING
