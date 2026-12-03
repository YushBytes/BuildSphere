"""MeteredLLMClient: every attempt is reserved and settled; cancellation and deadlines stop new attempts."""

from datetime import UTC, datetime, timedelta

import pytest

from src.llm import LLMBudgetExceededError, LLMCancelledError, LLMRequestError, LLMUnavailableError
from src.llm.base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from src.llm.metering import MeteredLLMClient, Reservation, estimate_tokens
from src.llm.retry import RetryPolicy


class Provider(LLMClient):
    provider_name, model_name = "fake", "fake-1"

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate(self, prompt):  # pragma: no cover
        raise NotImplementedError

    def complete(self, request):
        self.calls += 1
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResponse(text=item, provider="fake", model="fake-1", usage=TokenUsage(10, 5, 15))


class Meter:
    def __init__(self, allow=99):
        self.allow = allow
        self.reserved, self.settled = [], []

    def reserve(self, estimate):
        if len(self.reserved) >= self.allow:
            raise LLMBudgetExceededError("no budget")
        self.reserved.append(estimate)
        return Reservation(id=f"r{len(self.reserved)}", estimate=estimate)

    def settle(self, reservation, *, outcome, usage, failure_category):
        self.settled.append((reservation.id, outcome, usage, failure_category))


def client(provider, meter, **kwargs):
    kwargs.setdefault("retry_policy", RetryPolicy(max_attempts=3))
    return MeteredLLMClient(provider, meter, sleep=lambda s: None, **kwargs)


def test_every_attempt_including_failures_is_reserved_and_settled():
    provider, meter = Provider(LLMUnavailableError("down"), LLMUnavailableError("down"), "ok"), Meter()
    assert client(provider, meter).complete(LLMRequest(prompt="hello")).text == "ok"
    assert provider.calls == 3 and len(meter.reserved) == 3
    assert [(o, c) for _, o, _, c in meter.settled] == [
        ("failed", "LLMUnavailableError"),
        ("failed", "LLMUnavailableError"),
        ("succeeded", None),
    ]
    assert meter.settled[-1][2] == TokenUsage(10, 5, 15)


def test_non_retryable_failures_are_not_retried():
    provider, meter = Provider(LLMRequestError("bad")), Meter()
    with pytest.raises(LLMRequestError):
        client(provider, meter).complete(LLMRequest(prompt="x"))
    assert provider.calls == 1 and meter.settled[0][1] == "failed"


def test_unexpected_exceptions_still_settle():
    provider, meter = Provider(RuntimeError("bug")), Meter()
    with pytest.raises(RuntimeError):
        client(provider, meter).complete(LLMRequest(prompt="x"))
    assert meter.settled == [("r1", "failed", None, "unexpected")]


def test_denied_reservation_means_no_provider_call():
    provider, meter = Provider(LLMUnavailableError("down"), "ok"), Meter(allow=1)
    with pytest.raises(LLMBudgetExceededError):
        client(provider, meter).complete(LLMRequest(prompt="x"))
    assert provider.calls == 1  # the retry was refused before reaching the provider


def test_cancellation_stops_before_any_attempt():
    provider, meter = Provider("ok"), Meter()
    with pytest.raises(LLMCancelledError):
        client(provider, meter, should_stop=lambda: True).complete(LLMRequest(prompt="x"))
    assert provider.calls == 0 and meter.reserved == []


def test_deadline_stops_new_attempts_and_retries_that_would_overrun():
    now = datetime(2026, 12, 3, tzinfo=UTC)
    provider, meter = Provider("ok"), Meter()
    with pytest.raises(LLMCancelledError):
        client(provider, meter, deadline=now, clock=lambda: now).complete(LLMRequest(prompt="x"))
    assert provider.calls == 0
    provider = Provider(LLMUnavailableError("down"), "ok")
    with pytest.raises(LLMUnavailableError):  # 0.5 s left, the retry needs to wait longer
        client(
            provider,
            Meter(),
            deadline=now + timedelta(seconds=0.5),
            clock=lambda: now,
            retry_policy=RetryPolicy(max_attempts=3, initial_delay_seconds=1.0),
        ).complete(LLMRequest(prompt="x"))
    assert provider.calls == 1


def test_estimates_cover_prompt_schema_and_output_cap():
    req = LLMRequest(prompt="x" * 300, system_instruction="y" * 30, json_schema={"type": "object"})
    assert estimate_tokens(req) >= 110
    meter = Meter()
    client(Provider("ok"), meter, default_max_output_tokens=777).complete(req)
    assert meter.reserved[0].output_tokens == 777
