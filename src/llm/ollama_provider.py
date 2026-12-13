"""Bounded, loopback-only Ollama adapter for the shared intelligence workflow."""

import asyncio
import json
import time
from collections.abc import Callable
from contextlib import suppress
from typing import Any

import httpx

from .base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from .errors import LLMResponseError, LLMTimeoutError, LLMUnavailableError

ORIGIN = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:4b"
DEFAULT_DIGEST = "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"


class OllamaClient(LLMClient):
    provider_name = "ollama"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        check: Callable[[], None] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.model_name = model
        self.check = check
        self.transport = transport

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return asyncio.run(self._await_response(path, payload))
        except (TimeoutError, httpx.TimeoutException):
            raise LLMTimeoutError("The local Ollama service timed out.") from None
        except httpx.HTTPError:
            raise LLMUnavailableError("The local Ollama service is unavailable or rejected the request.") from None

    async def _await_response(self, path: str, payload: dict[str, Any] | None) -> dict[str, Any]:
        if self.check is None:
            return await self._read_response(path, payload)
        self.check()
        operation = asyncio.create_task(self._read_response(path, payload))
        try:
            while not operation.done():
                await asyncio.wait({operation}, timeout=0.25)
                self.check()
            return operation.result()
        finally:
            if not operation.done():
                operation.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await operation

    async def _read_response(self, path: str, payload: dict[str, Any] | None) -> dict[str, Any]:
        generation = path == "/api/generate"
        data = bytearray()
        async with asyncio.timeout(90 if generation else 3):
            async with (
                httpx.AsyncClient(
                    base_url=ORIGIN,
                    timeout=httpx.Timeout(75 if generation else 3, connect=2),
                    trust_env=False,
                    follow_redirects=False,
                    transport=self.transport,
                ) as client,
                client.stream("POST" if payload else "GET", path, json=payload) as response,
            ):
                response.raise_for_status()
                async for chunk in response.aiter_bytes(1024):
                    data.extend(chunk)
                    if len(data) > 256 * 1024:
                        raise LLMResponseError("The local service response exceeded its size budget.")
        try:
            result = json.loads(data)
        except (ValueError, UnicodeError):
            raise LLMResponseError("The local service returned invalid JSON.") from None
        if not isinstance(result, dict):
            raise LLMResponseError("The local service returned an invalid response.")
        return result

    def installed_digest(self) -> str:
        # Only the server-approved built-in tag may be submitted. Reject cloud aliases and remote model records.
        records = self._request("/api/tags").get("models")
        for model in records if isinstance(records, list) else []:
            if not isinstance(model, dict) or model.get("name") != self.model_name:
                continue
            digest = model.get("digest")
            size = model.get("size")
            if (
                self.model_name == DEFAULT_MODEL
                and isinstance(size, int)
                and size > 0
                and not model.get("remote_model")
                and not model.get("remote_host")
                and digest == DEFAULT_DIGEST
            ):
                return DEFAULT_DIGEST
        raise LLMUnavailableError("The approved local Ollama model is unavailable.")

    def generate(self, prompt: str) -> str:
        return self.complete(LLMRequest(prompt=prompt)).text

    def complete(self, request: LLMRequest) -> LLMResponse:
        if len(request.prompt.encode("utf-8")) > 4800:
            raise LLMResponseError("The local inference input exceeded its size budget.")
        if self.check:
            self.check()
        digest = self.installed_digest()
        started = time.monotonic()
        payload = {
            "model": self.model_name,
            "system": request.system_instruction or "",
            "prompt": request.prompt,
            "stream": False,
            "think": False,
            "keep_alive": "30s",
            "options": {
                "num_ctx": 4096,
                "num_predict": max(1, min(request.max_output_tokens or 256, 640)),
                "temperature": 0,
            },
        }
        if request.json_schema is not None:
            payload["format"] = request.json_schema
        result = self._request("/api/generate", payload)
        if (
            result.get("done") is not True
            or result.get("done_reason") != "stop"
            or result.get("model") != self.model_name
            or not isinstance(result.get("response"), str)
        ):
            raise LLMResponseError("The local model returned an incomplete or invalid response.")
        if self.installed_digest() != digest:
            raise LLMResponseError("The installed model changed during inference.")
        return LLMResponse(
            text=result["response"],
            provider=self.provider_name,
            model=self.model_name,
            latency_ms=round((time.monotonic() - started) * 1000),
            usage=TokenUsage(prompt_tokens=result.get("prompt_eval_count"), completion_tokens=result.get("eval_count")),
            metadata={"digest": digest, "load_duration_ns": result.get("load_duration")},
        )
