from functools import lru_cache

import google.generativeai as genai

from src.config import get_settings
from .base import LLMClient


class GeminiProvider(LLMClient):
    """LLMClient backed by Google's Gemini SDK."""

    def __init__(self, api_key: str, model_name: str, timeout_seconds: float = 60.0):
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        genai.configure(api_key=api_key)
        self._model = genai.GenerativeModel(model_name)
        self._timeout_seconds = timeout_seconds

    def generate(self, prompt: str) -> str:
        response = self._model.generate_content(prompt, request_options={"timeout": self._timeout_seconds})
        return response.text.strip()


@lru_cache(maxsize=1)
def get_llm_client() -> LLMClient:
    """
    Returns the process-wide LLM client, configured once from settings.

    Extension point: to add another provider later, branch on a
    `settings.llm_provider` value here and return the matching
    LLMClient implementation. Nothing else in the codebase needs to change.
    """
    settings = get_settings()
    return GeminiProvider(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        timeout_seconds=settings.llm_request_timeout_seconds,
    )
