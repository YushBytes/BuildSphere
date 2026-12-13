import asyncio
import time

import httpx
import pytest

from src.llm.base import LLMRequest
from src.llm.errors import LLMUnavailableError
from src.llm.ollama_provider import DEFAULT_DIGEST, DEFAULT_MODEL, OllamaClient


def test_loopback_redirect_is_never_followed():
    def reject(request):
        assert str(request.url) == "http://127.0.0.1:11434/api/tags"
        return httpx.Response(307, headers={"Location": "http://example.invalid/api/tags"})

    with pytest.raises(LLMUnavailableError):
        OllamaClient(transport=httpx.MockTransport(reject)).installed_digest()


def test_local_provider_closes_inflight_request_on_cancellation():
    class Cancelled(Exception):
        pass

    started = None
    closed = False

    async def transport(request):
        nonlocal started, closed
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": DEFAULT_MODEL, "digest": DEFAULT_DIGEST, "size": 100}]}
            )
        started = time.monotonic()
        try:
            await asyncio.sleep(30)
        finally:
            closed = True

    def check():
        if started is not None and time.monotonic() - started > 0.1:
            raise Cancelled()

    with pytest.raises(Cancelled):
        OllamaClient(check=check, transport=httpx.MockTransport(transport)).complete(LLMRequest("Explain this."))
    assert closed


def test_explicit_structured_teaching_budget_is_bounded_without_changing_default():
    import json

    observed = []

    def transport(request):
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": DEFAULT_MODEL, "digest": DEFAULT_DIGEST, "size": 100}]}
            )
        payload = json.loads(request.content)
        observed.append(payload["options"]["num_predict"])
        assert payload["think"] is False and payload["options"]["num_ctx"] == 4096
        return httpx.Response(200, json={"done": True, "done_reason": "stop", "model": DEFAULT_MODEL, "response": "{}"})

    client = OllamaClient(transport=httpx.MockTransport(transport))
    for budget in [None, 640, 100000, -1]:
        client.complete(LLMRequest("Explain selected code.", max_output_tokens=budget))
    assert observed == [256, 640, 640, 1]
