"""Bounded retry for transient LLM failures. Never retries forever, never retries non-retryable errors."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from .errors import LLMError

logger = logging.getLogger("buildsphere.llm.retry")

T = TypeVar("T")


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    initial_delay_seconds: float = 1.0
    max_delay_seconds: float = 10.0
    multiplier: float = 2.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.initial_delay_seconds < 0 or self.max_delay_seconds < 0:
            raise ValueError("delays must be non-negative")

    def delay_for(self, attempt: int) -> float:
        """Delay after the given (1-indexed) failed attempt."""
        return min(self.initial_delay_seconds * (self.multiplier ** (attempt - 1)), self.max_delay_seconds)


def call_with_retry(
    fn: Callable[[], T],
    policy: RetryPolicy,
    *,
    sleep: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, LLMError], None] | None = None,
) -> T:
    """
    Calls `fn`, retrying only `LLMError`s whose `retryable` is True, at most
    `policy.max_attempts` times in total. The last error is re-raised.
    """
    attempt = 1
    while True:
        try:
            return fn()
        except LLMError as exc:
            if not exc.retryable or attempt >= policy.max_attempts:
                raise
            delay = policy.delay_for(attempt)
            logger.warning(
                "Retryable LLM error (%s, attempt %d/%d); retrying in %.1fs",
                type(exc).__name__,
                attempt,
                policy.max_attempts,
                delay,
            )
            if on_retry is not None:
                on_retry(attempt, exc)
            sleep(delay)
            attempt += 1
