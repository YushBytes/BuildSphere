"""One mapping from provider/budget errors to Boom task failures, shared by Intelligence steps and agents."""

from src.boom.engine import TaskCancelled, TaskContext, TaskFailure
from src.llm import LLMBudgetExceededError, LLMCancelledError, LLMError


def task_failure_for(exc: LLMError, ctx: TaskContext) -> TaskFailure | TaskCancelled:
    """Never carries provider messages: codes and fixed, user-safe text only."""
    if isinstance(exc, LLMBudgetExceededError):
        return TaskFailure(exc.code, "The usage budget does not allow this provider call.", retryable=False)
    if isinstance(exc, LLMCancelledError):
        if ctx.cancelled.is_set():
            return TaskCancelled()
        return TaskFailure("ATTEMPT_INTERRUPTED", "The attempt stopped before calling the provider.", retryable=True)
    code = "PROVIDER_" + type(exc).__name__.removeprefix("LLM").removesuffix("Error").upper()
    return TaskFailure(code, "The AI provider could not complete the request.", retryable=exc.retryable)
