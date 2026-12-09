"""
Metered, cancellable, deadline-aware LLM access (Phase 3, ADR-008).

`MeteredLLMClient` wraps a single-attempt provider adapter and owns the
retry loop, so EVERY provider attempt — including retries and failures — is
reserved against the budget before it runs and settled afterwards:

    for each attempt:
        stop requested or deadline passed?  -> LLMCancelledError (no call)
        meter.reserve(estimate)              -> LLMBudgetExceededError (no call)
        provider.complete(request)           (one HTTP attempt)
        meter.settle(reservation, outcome, usage)
        retryable failure and time left?     -> back off and loop

The meter is a protocol so this module has no database dependency; the
ledger implementation lives in src/platform/usage.
"""

import math
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol

from .base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from .errors import LLMBudgetExceededError, LLMCancelledError, LLMError, LLMResponseError
from .retry import RetryPolicy

DEFAULT_MAX_OUTPUT_TOKENS = 8192
CHARS_PER_TOKEN_ESTIMATE = 3  # conservative: most tokenizers average more characters per token


@dataclass(frozen=True)
class UsageEstimate:
    provider: str
    model: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Reservation:
    id: str
    estimate: UsageEstimate


class UsageMeter(Protocol):
    def reserve(self, estimate: UsageEstimate) -> Reservation:
        """Atomically reserves budget or raises LLMBudgetExceededError."""
        ...

    def settle(
        self, reservation: Reservation, *, outcome: str, usage: TokenUsage | None, failure_category: str | None
    ) -> None:
        """Records the attempt's outcome; settling the same reservation twice has no effect."""
        ...


def estimate_tokens(request: LLMRequest) -> int:
    import json

    chars = len(request.prompt) + len(request.system_instruction or "")
    if request.json_schema is not None:
        chars += len(json.dumps(request.json_schema, separators=(",", ":")))
    return max(1, math.ceil(chars / CHARS_PER_TOKEN_ESTIMATE))


class MeteredLLMClient(LLMClient):
    def __init__(
        self,
        provider: LLMClient,
        meter: UsageMeter,
        *,
        retry_policy: RetryPolicy | None = None,
        should_stop: Callable[[], bool] | None = None,
        deadline: datetime | None = None,
        default_max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.provider = provider
        self.provider_name = provider.provider_name
        self.model_name = provider.model_name
        self.meter = meter
        self.retry_policy = retry_policy or RetryPolicy()
        self.should_stop = should_stop or (lambda: False)
        self.deadline = deadline
        self.default_max_output_tokens = default_max_output_tokens
        self.clock = clock
        self.sleep = sleep

    def generate(self, prompt: str) -> str:
        return self.complete(LLMRequest(prompt=prompt)).text

    def _check_can_start(self) -> None:
        if self.should_stop():
            raise LLMCancelledError("the task was cancelled or lost its lease; no further provider calls")
        if self.deadline is not None and self.clock() >= self.deadline:
            raise LLMCancelledError("the task deadline passed; no further provider calls")

    def complete(self, request: LLMRequest) -> LLMResponse:
        if request.max_output_tokens is None:
            request = replace(request, max_output_tokens=self.default_max_output_tokens)
        estimate = UsageEstimate(
            provider=self.provider_name,
            model=self.model_name,
            input_tokens=estimate_tokens(request),
            output_tokens=request.max_output_tokens or 0,
        )
        attempt = 1
        while True:
            self._check_can_start()
            reservation = self.meter.reserve(estimate)
            try:
                response = self.provider.complete(request)
            except LLMError as exc:
                self.meter.settle(reservation, outcome="failed", usage=None, failure_category=type(exc).__name__)
                if not exc.retryable or attempt >= self.retry_policy.max_attempts:
                    raise
                delay = self.retry_policy.delay_for(attempt)
                if self.deadline is not None and (self.deadline - self.clock()).total_seconds() <= delay:
                    raise
                self.sleep(delay)
                attempt += 1
                continue
            except BaseException:
                self.meter.settle(reservation, outcome="failed", usage=None, failure_category="unexpected")
                raise
            self.meter.settle(reservation, outcome="succeeded", usage=response.usage, failure_category=None)
            return response

    def stream(self, request: LLMRequest) -> Generator[LLMResponse, None, None]:
        """One reserved attempt. Never retry a partially consumed provider stream."""
        if request.max_output_tokens is None:
            request = replace(request, max_output_tokens=self.default_max_output_tokens)
        self._check_can_start()
        reservation = self.meter.reserve(
            UsageEstimate(
                provider=self.provider_name,
                model=self.model_name,
                input_tokens=estimate_tokens(request),
                output_tokens=request.max_output_tokens or 0,
            )
        )
        usage = None
        completed = False
        failure = "stream_abandoned"
        responses = None
        try:
            responses = iter(self.provider.stream(request))
            seen = False
            for response in responses:
                self._check_can_start()
                seen = True
                if response.usage is not None:
                    usage = response.usage
                yield response
            if not seen:
                raise LLMResponseError("The provider returned an empty stream.")
            completed = True
        except BaseException as exc:
            failure = type(exc).__name__ if isinstance(exc, LLMError) else "stream_abandoned"
            raise
        finally:
            try:
                close = getattr(responses, "close", None)
                if callable(close):
                    close()
            finally:
                self.meter.settle(
                    reservation,
                    outcome="succeeded" if completed else "failed",
                    usage=usage if completed else None,
                    failure_category=None if completed else failure,
                )


__all__ = [
    "MeteredLLMClient",
    "UsageMeter",
    "UsageEstimate",
    "Reservation",
    "estimate_tokens",
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "LLMBudgetExceededError",
    "LLMCancelledError",
]
