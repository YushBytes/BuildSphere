"""
The single, explicit state machine governing BoomRun.status.

No other module may assign to `run.status` directly — every transition
goes through `apply_transition()` so illegal transitions are rejected in
one place instead of scattered across services/stages/workers.

Phase 2 only ever drives PENDING -> PLANNING -> ASSEMBLING -> BUILDING ->
VALIDATING -> DONE (plus FAILED/CANCELLED from any active state). HEALING
and DEPLOYING are reserved for later phases: they're modeled here so the
enum/transition table doesn't need another migration when self-healing and
deployment land, but no Phase 2 code path ever requests them.
"""
from datetime import datetime, timezone
from typing import Optional

from src.boom.exceptions import InvalidTransitionError
from src.boom.models.enums import BoomRunStatus

TERMINAL_STATUSES = {BoomRunStatus.DONE, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED}

_ALLOWED_TRANSITIONS = {
    BoomRunStatus.PENDING: {BoomRunStatus.PLANNING, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.PLANNING: {BoomRunStatus.ASSEMBLING, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.ASSEMBLING: {BoomRunStatus.BUILDING, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.BUILDING: {BoomRunStatus.VALIDATING, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.VALIDATING: {BoomRunStatus.DONE, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    # Reserved — unreachable in Phase 2 (see module docstring).
    BoomRunStatus.HEALING: {BoomRunStatus.DEPLOYING, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.DEPLOYING: {BoomRunStatus.DONE, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED},
    BoomRunStatus.DONE: set(),
    BoomRunStatus.FAILED: set(),
    BoomRunStatus.CANCELLED: set(),
}

CANCELLABLE_STATUSES = {
    status for status, targets in _ALLOWED_TRANSITIONS.items() if BoomRunStatus.CANCELLED in targets
}


def is_terminal(status: BoomRunStatus) -> bool:
    return status in TERMINAL_STATUSES


def can_transition(current: BoomRunStatus, target: BoomRunStatus) -> bool:
    if current == target:
        return False
    return target in _ALLOWED_TRANSITIONS.get(current, set())


def apply_transition(run, target: BoomRunStatus, *, now: Optional[datetime] = None) -> None:
    """
    Mutates `run.status` (and started_at/completed_at) in place.

    Takes any object with a `.status` / `.started_at` / `.completed_at`
    attribute — not typed to BoomRun specifically — so unit tests can
    exercise the transition table against a plain fake without a database.
    """
    now = now or datetime.now(timezone.utc)
    if not can_transition(run.status, target):
        raise InvalidTransitionError(
            f"Cannot transition Boom run from {run.status.value!r} to {target.value!r}."
        )
    run.status = target
    if target == BoomRunStatus.PLANNING and getattr(run, "started_at", None) is None:
        run.started_at = now
    if target in TERMINAL_STATUSES:
        run.completed_at = now
