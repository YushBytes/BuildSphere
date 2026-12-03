"""Selects and configures the process-wide LLM provider from settings."""

from functools import lru_cache

from src.config import get_settings

from .base import LLMClient
from .errors import LLMConfigurationError
from .retry import RetryPolicy

SUPPORTED_PROVIDERS = ("gemini",)


@lru_cache(maxsize=1)
def get_provider() -> LLMClient:
    """
    The configured provider adapter making exactly ONE attempt per call.
    Retries belong to MeteredLLMClient so that every attempt is metered.
    """
    settings = get_settings()
    if settings.llm_provider.lower() == "gemini":
        from .gemini_provider import GeminiProvider

        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.llm_request_timeout_seconds,
            retry_policy=RetryPolicy(max_attempts=1),
            native_json_schema=settings.gemini_native_json_schema,
        )
    if settings.llm_provider.lower() == "fake":
        # Deterministic, offline; refused in production by configuration (src/config.py).
        from .fake_provider import FakeProvider

        return FakeProvider(settings.fake_llm_script or "{}")
    raise LLMConfigurationError(
        f"Unsupported LLM_PROVIDER {settings.llm_provider!r}; supported: {', '.join(SUPPORTED_PROVIDERS)}"
    )
