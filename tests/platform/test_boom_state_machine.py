"""
Unit tests for the Boom state machine (src/boom/state_machine/transitions.py).

Deliberately does not touch the database — apply_transition() only needs
an object with .status/.started_at/.completed_at, so a plain fake is used.
"""
from datetime import datetime, timezone

import pytest

from src.boom.exceptions import InvalidTransitionError
from src.boom.models.enums import BoomRunStatus
from src.boom.state_machine import (
    CANCELLABLE_STATUSES,
    TERMINAL_STATUSES,
    apply_transition,
    can_transition,
    is_terminal,
)


class FakeRun:
    def __init__(self, status):
        self.status = status
        self.started_at = None
        self.completed_at = None


LEGAL_PATH = [
    (BoomRunStatus.PENDING, BoomRunStatus.PLANNING),
    (BoomRunStatus.PLANNING, BoomRunStatus.ASSEMBLING),
    (BoomRunStatus.ASSEMBLING, BoomRunStatus.BUILDING),
    (BoomRunStatus.BUILDING, BoomRunStatus.VALIDATING),
    (BoomRunStatus.VALIDATING, BoomRunStatus.DONE),
]


@pytest.mark.parametrize("current,target", LEGAL_PATH)
def test_legal_forward_transitions(current, target):
    run = FakeRun(current)
    apply_transition(run, target)
    assert run.status == target


@pytest.mark.parametrize(
    "current", [BoomRunStatus.PENDING, BoomRunStatus.PLANNING, BoomRunStatus.ASSEMBLING,
                BoomRunStatus.BUILDING, BoomRunStatus.VALIDATING],
)
def test_any_active_state_can_fail(current):
    run = FakeRun(current)
    apply_transition(run, BoomRunStatus.FAILED)
    assert run.status == BoomRunStatus.FAILED
    assert run.completed_at is not None


@pytest.mark.parametrize(
    "current", [BoomRunStatus.PENDING, BoomRunStatus.PLANNING, BoomRunStatus.ASSEMBLING,
                BoomRunStatus.BUILDING, BoomRunStatus.VALIDATING],
)
def test_any_cancellable_state_can_cancel(current):
    assert current in CANCELLABLE_STATUSES
    run = FakeRun(current)
    apply_transition(run, BoomRunStatus.CANCELLED)
    assert run.status == BoomRunStatus.CANCELLED
    assert run.completed_at is not None


@pytest.mark.parametrize(
    "current,target",
    [
        (BoomRunStatus.DONE, BoomRunStatus.BUILDING),
        (BoomRunStatus.FAILED, BoomRunStatus.PLANNING),
        (BoomRunStatus.CANCELLED, BoomRunStatus.BUILDING),
        (BoomRunStatus.PENDING, BoomRunStatus.BUILDING),  # skipping stages is illegal
        (BoomRunStatus.PENDING, BoomRunStatus.DONE),
        (BoomRunStatus.BUILDING, BoomRunStatus.PLANNING),  # no going backwards
        (BoomRunStatus.VALIDATING, BoomRunStatus.ASSEMBLING),
    ],
)
def test_illegal_transitions_rejected(current, target):
    run = FakeRun(current)
    with pytest.raises(InvalidTransitionError):
        apply_transition(run, target)
    assert run.status == current  # unchanged


@pytest.mark.parametrize("terminal", [BoomRunStatus.DONE, BoomRunStatus.FAILED, BoomRunStatus.CANCELLED])
def test_terminal_states_accept_no_further_transitions(terminal):
    for target in BoomRunStatus:
        if target == terminal:
            continue
        assert not can_transition(terminal, target)


def test_same_status_is_not_a_transition():
    assert can_transition(BoomRunStatus.PLANNING, BoomRunStatus.PLANNING) is False


def test_is_terminal():
    for status in TERMINAL_STATUSES:
        assert is_terminal(status)
    assert not is_terminal(BoomRunStatus.PLANNING)


def test_started_at_set_on_first_planning_transition_only():
    run = FakeRun(BoomRunStatus.PENDING)
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    apply_transition(run, BoomRunStatus.PLANNING, now=t0)
    assert run.started_at == t0


def test_healing_and_deploying_reserved_but_defined():
    # Not reachable by any Phase 2 code path, but the transition table
    # already models them so a future phase doesn't need another migration.
    run = FakeRun(BoomRunStatus.HEALING)
    apply_transition(run, BoomRunStatus.DEPLOYING)
    assert run.status == BoomRunStatus.DEPLOYING
