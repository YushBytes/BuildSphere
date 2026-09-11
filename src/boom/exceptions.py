"""Boom-specific exceptions, translated to HTTP responses in src/platform/api/."""


class BoomError(Exception):
    """Base class for all Boom orchestration errors."""


class InvalidTransitionError(BoomError):
    """A state-machine transition was rejected because it isn't legal."""


class UnknownStageError(BoomError):
    """A stage name has no registered implementation (allowlist violation)."""


class PlanValidationError(BoomError):
    """The resolved intent manifest fails plugin/dependency validation."""


class RunNotCancellableError(BoomError):
    """A cancellation was requested for a run already in a terminal state."""


class StageExecutionError(BoomError):
    """
    Raised by a stage's execute() to signal failure in a structured way.

    `retryable` tells the executor whether bounded retries should be
    attempted (e.g. a transient LLM/network error) or whether the run
    should fail immediately (e.g. a configuration/validation error that
    will never succeed on retry).
    """

    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable
