"""Selects and configures the process-wide LLM provider from settings."""

from functools import lru_cache

from src.config import get_settings

from .base import LLMClient
from .errors import LLMConfigurationError
from .retry import RetryPolicy

SUPPORTED_PROVIDERS = ("gemini",)


@lru_cache(maxsize=1)
def get_llm_client() -> LLMClient:
    """
    Returns the configured provider. Only providers with a real, tested
    adapter are accepted; adding one means implementing LLMClient.complete()
    and adding a branch here — nothing else in the codebase changes.
    """
    settings = get_settings()
    provider = settings.llm_provider.lower()
    if provider == "gemini":
        from .gemini_provider import GeminiProvider

        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.llm_request_timeout_seconds,
            retry_policy=RetryPolicy(max_attempts=settings.llm_max_attempts),
            native_json_schema=settings.gemini_native_json_schema,
        )
    raise LLMConfigurationError(
        f"Unsupported LLM_PROVIDER {settings.llm_provider!r}; supported: {', '.join(SUPPORTED_PROVIDERS)}"
    )
