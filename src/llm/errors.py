"""
Provider-independent LLM errors.

Every provider adapter translates its SDK's exceptions into these, so
callers (intent parser, Intelligence services, Boom stages) never depend on
a specific SDK. Messages carry only an HTTP status and a short provider
status string — never response bodies, prompts, or credentials.
"""


class LLMError(Exception):
    """Base class. `retryable` tells the retry policy whether another attempt can help."""

    retryable: bool = False

    def __init__(self, message: str, *, provider: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class LLMConfigurationError(LLMError):
    """Provider not configured (e.g. missing API key, unknown provider name)."""


class LLMAuthenticationError(LLMError):
    """Credentials rejected (401/403)."""


class LLMRequestError(LLMError):
    """The request itself was rejected (other 4xx); retrying the same request won't help."""


class LLMRateLimitError(LLMError):
    """Rate limit or quota exceeded (429)."""

    retryable = True


class LLMTimeoutError(LLMError):
    """The request exceeded its timeout."""

    retryable = True


class LLMUnavailableError(LLMError):
    """Provider-side or network failure (5xx, connection errors)."""

    retryable = True


class LLMResponseError(LLMError):
    """The provider returned no usable content (empty or blocked response)."""


class LLMBudgetExceededError(LLMError):
    """The usage budget does not allow this provider attempt (no call was made)."""

    def __init__(self, message: str, *, code: str = "BUDGET_EXHAUSTED", **kwargs):
        super().__init__(message, **kwargs)
        self.code = code


class LLMCancelledError(LLMError):
    """The caller's task was cancelled, lost its lease or passed its deadline (no call was made)."""
