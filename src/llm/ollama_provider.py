"""Bounded, loopback-only Ollama adapter for the shared intelligence workflow."""

import asyncio
import json
import time
from collections.abc import Callable
from contextlib import suppress
from queue import Empty, Full, Queue
from threading import Event, Thread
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
        synthesis_timeout: bool = False,
    ):
        self.model_name = model
        self.check = check
        self.transport = transport
        self.synthesis_timeout = synthesis_timeout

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
        total, read = (140, 130) if self.synthesis_timeout else (90, 75)
        async with asyncio.timeout(total if generation else 3):
            async with (
                httpx.AsyncClient(
                    base_url=ORIGIN,
                    timeout=httpx.Timeout(read if generation else 3, connect=2),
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

    def stream(self, request: LLMRequest):
        """Real bounded NDJSON deltas; closing the iterator closes the HTTP request.

        The caller's cancellation check stays on its own thread (and DB session).
        Deltas are provisional data, never validated speakable claims.
        """
        if len(request.prompt.encode("utf-8")) > 4800:
            raise LLMResponseError("The local inference input exceeded its size budget.")
        digest = self.installed_digest()
        queue: Queue = Queue(maxsize=16)
        stopped = Event()
        control: dict[str, Any] = {}
        started = time.monotonic()
        payload = {
            "model": self.model_name,
            "system": request.system_instruction or "",
            "prompt": request.prompt,
            "stream": True,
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

        async def offer(value):
            while not stopped.is_set():
                try:
                    queue.put_nowait(value)
                    return
                except Full:
                    await asyncio.sleep(0.025)

        async def pump():
            control.update(loop=asyncio.get_running_loop(), task=asyncio.current_task())
            buffer = bytearray()
            total = 0
            finished = False
            try:
                async with asyncio.timeout(90):
                    async with (
                        httpx.AsyncClient(
                            base_url=ORIGIN,
                            timeout=httpx.Timeout(75, connect=2),
                            trust_env=False,
                            follow_redirects=False,
                            transport=self.transport,
                        ) as client,
                        client.stream("POST", "/api/generate", json=payload) as response,
                    ):
                        response.raise_for_status()
                        async for chunk in response.aiter_bytes():
                            total += len(chunk)
                            if total > 256 * 1024:
                                raise LLMResponseError("The local stream exceeded its size budget.")
                            buffer.extend(chunk)
                            while b"\n" in buffer:
                                line, _, tail = buffer.partition(b"\n")
                                buffer = bytearray(tail)
                                if line.strip():
                                    record = json.loads(line)
                                    if not isinstance(record, dict) or record.get("model") != self.model_name:
                                        raise LLMResponseError("The local stream changed model identity.")
                                    await offer(record)
                                    finished = record.get("done") is True
                            if stopped.is_set():
                                return
                        if buffer.strip():
                            record = json.loads(buffer)
                            if not isinstance(record, dict) or record.get("model") != self.model_name:
                                raise LLMResponseError("The local stream changed model identity.")
                            await offer(record)
                            finished = record.get("done") is True
                        if not finished:
                            raise LLMResponseError("The local stream ended before completion.")
            except asyncio.CancelledError:
                pass
            except (TimeoutError, httpx.TimeoutException):
                await offer(LLMTimeoutError("The local Ollama stream timed out."))
            except httpx.HTTPError:
                await offer(LLMUnavailableError("The local Ollama stream is unavailable."))
            except (ValueError, UnicodeError):
                await offer(LLMResponseError("The local stream returned invalid JSON."))
            except LLMResponseError as error:
                await offer(error)
            finally:
                await offer(None)

        thread = Thread(target=lambda: asyncio.run(pump()), daemon=True, name="local-ollama-stream")
        thread.start()
        first_token_ms = None
        final = False
        try:
            while True:
                if self.check:
                    self.check()
                try:
                    record = queue.get(timeout=0.1)
                except Empty:
                    if not thread.is_alive():
                        raise LLMResponseError("The local stream stopped unexpectedly.") from None
                    continue
                if record is None:
                    break
                if isinstance(record, Exception):
                    raise record
                delta = record.get("response", "")
                if not isinstance(delta, str) or final:
                    raise LLMResponseError("The local stream returned an invalid delta.")
                elapsed = round((time.monotonic() - started) * 1000)
                if delta and first_token_ms is None:
                    first_token_ms = elapsed
                final = record.get("done") is True
                if final:
                    if record.get("done_reason") != "stop" or self.installed_digest() != digest:
                        raise LLMResponseError("The local stream was truncated or its model changed.")
                yield LLMResponse(
                    text=delta,
                    provider=self.provider_name,
                    model=self.model_name,
                    latency_ms=elapsed,
                    usage=TokenUsage(
                        prompt_tokens=record.get("prompt_eval_count"), completion_tokens=record.get("eval_count")
                    )
                    if final
                    else None,
                    metadata={
                        "digest": digest,
                        "time_to_first_token_ms": first_token_ms,
                        "stream_final": final,
                    },
                )
            if not final:
                raise LLMResponseError("The local stream did not provide a complete response.")
        finally:
            stopped.set()
            if "loop" in control:
                with suppress(RuntimeError):
                    control["loop"].call_soon_threadsafe(control["task"].cancel)
            thread.join(timeout=1)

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
