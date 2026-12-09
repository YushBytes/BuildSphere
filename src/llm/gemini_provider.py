"""
Google Gemini adapter, built on the supported Google Gen AI SDK
(`google-genai`). The previous `google-generativeai` SDK has reached end of
support; see docs/decisions/ADR-003-llm-provider-abstraction.md.
"""

import logging
import time
from collections.abc import Callable, Iterator
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from .base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from .errors import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMError,
    LLMRateLimitError,
    LLMRequestError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from .retry import RetryPolicy, call_with_retry

logger = logging.getLogger("buildsphere.llm.gemini")

PROVIDER = "gemini"


def _normalize_api_error(exc: Any) -> LLMError:
    """Maps a google-genai APIError to a provider-independent error (no response body in the message)."""
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None) or ""
    message = f"Gemini API error {code} {status}".strip()
    if code == 429:
        return LLMRateLimitError(message, provider=PROVIDER, status_code=code)
    if code in (401, 403):
        return LLMAuthenticationError(message, provider=PROVIDER, status_code=code)
    if code in (408, 504):
        return LLMTimeoutError(message, provider=PROVIDER, status_code=code)
    if isinstance(code, int) and code >= 500:
        return LLMUnavailableError(message, provider=PROVIDER, status_code=code)
    return LLMRequestError(message, provider=PROVIDER, status_code=code)


def _normalize_transport_error(exc: BaseException) -> LLMError:
    name = type(exc).__name__.lower()
    if isinstance(exc, TimeoutError) or "timeout" in name:
        return LLMTimeoutError("Gemini request timed out", provider=PROVIDER)
    return LLMUnavailableError(f"Gemini transport error ({type(exc).__name__})", provider=PROVIDER)


class GeminiProvider(LLMClient):
    """LLMClient backed by the Google Gen AI SDK."""

    provider_name = PROVIDER

    def __init__(
        self,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 60.0,
        *,
        retry_policy: RetryPolicy | None = None,
        native_json_schema: bool = False,
        client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not api_key and client is None:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured.", provider=PROVIDER)
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.retry_policy = retry_policy or RetryPolicy()
        # Native schema enforcement supports only a subset of JSON Schema and
        # has not been verified live for these schemas, so it is opt-in;
        # callers validate every response regardless.
        self.native_json_schema = native_json_schema
        self._sleep = sleep
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    def generate(self, prompt: str) -> str:
        return self.complete(LLMRequest(prompt=prompt)).text

    def _config(self, request: LLMRequest) -> types.GenerateContentConfig:
        kwargs: dict = {}
        if request.system_instruction:
            kwargs["system_instruction"] = request.system_instruction
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            kwargs["max_output_tokens"] = request.max_output_tokens
        if request.json_schema is not None:
            kwargs["response_mime_type"] = "application/json"
            if self.native_json_schema:
                kwargs["response_json_schema"] = request.json_schema
        return types.GenerateContentConfig(**kwargs)

    def complete(self, request: LLMRequest) -> LLMResponse:
        prompt = request.prompt
        if request.json_schema is not None and not self.native_json_schema:
            import json

            prompt = (
                f"{prompt}\n\nRespond with a single JSON object that conforms to this JSON Schema:\n"
                f"{json.dumps(request.json_schema, separators=(',', ':'))}"
            )
        config = self._config(request)

        def _call():
            try:
                return self._client.models.generate_content(model=self.model_name, contents=prompt, config=config)
            except genai_errors.APIError as exc:
                raise _normalize_api_error(exc) from None
            except LLMError:
                raise
            except Exception as exc:  # noqa: BLE001 — SDK/transport errors vary; normalize, never leak details
                raise _normalize_transport_error(exc) from None

        started = time.monotonic()
        response = call_with_retry(_call, self.retry_policy, sleep=self._sleep)
        latency_ms = int((time.monotonic() - started) * 1000)

        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise LLMResponseError("Gemini returned an empty or blocked response", provider=PROVIDER)

        usage = None
        meta = getattr(response, "usage_metadata", None)
        if meta is not None:
            usage = TokenUsage(
                prompt_tokens=getattr(meta, "prompt_token_count", None),
                completion_tokens=getattr(meta, "candidates_token_count", None),
                total_tokens=getattr(meta, "total_token_count", None),
            )
        model = getattr(response, "model_version", None) or self.model_name
        return LLMResponse(text=text.strip(), provider=PROVIDER, model=model, usage=usage, latency_ms=latency_ms)

    def stream(self, request: LLMRequest) -> Iterator[LLMResponse]:
        # Structured plans continue through the existing validated completion path.
        if request.json_schema is not None:
            yield self.complete(request)
            return
        started = time.monotonic()
        chunks = None
        saw_text = False
        try:
            chunks = self._client.models.generate_content_stream(
                model=self.model_name, contents=request.prompt, config=self._config(request)
            )
            for chunk in chunks:
                text = getattr(chunk, "text", None) or ""
                saw_text = saw_text or bool(text.strip())
                meta = getattr(chunk, "usage_metadata", None)
                usage = (
                    TokenUsage(
                        prompt_tokens=getattr(meta, "prompt_token_count", None),
                        completion_tokens=getattr(meta, "candidates_token_count", None),
                        total_tokens=getattr(meta, "total_token_count", None),
                    )
                    if meta is not None
                    else None
                )
                yield LLMResponse(
                    text=text,
                    provider=PROVIDER,
                    model=getattr(chunk, "model_version", None) or self.model_name,
                    usage=usage,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
            if not saw_text:
                raise LLMResponseError("Gemini returned an empty or blocked stream", provider=PROVIDER)
        except genai_errors.APIError as exc:
            raise _normalize_api_error(exc) from None
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001 — normalize SDK errors without exposing payloads
            raise _normalize_transport_error(exc) from None
        finally:
            close = getattr(chunks, "close", None)
            if callable(close):
                try:
                    close()
                except genai_errors.APIError as exc:
                    raise _normalize_api_error(exc) from None
                except Exception as exc:  # noqa: BLE001 — cleanup must not expose transport payloads
                    raise _normalize_transport_error(exc) from None
