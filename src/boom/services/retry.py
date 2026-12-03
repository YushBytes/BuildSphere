"""Bounded exponential backoff for stage retries. Configurable, capped."""

DEFAULT_BASE_SECONDS = 1.0
DEFAULT_CAP_SECONDS = 60.0


def compute_backoff(
    attempt_count: int, *, base_seconds: float = DEFAULT_BASE_SECONDS, cap_seconds: float = DEFAULT_CAP_SECONDS
) -> float:
    """attempt_count is 1-indexed (the attempt that just failed). base * 2^(attempt-1), capped."""
    delay = base_seconds * (2 ** max(attempt_count - 1, 0))
    return min(delay, cap_seconds)
