"""
Provider layer tests: Gemini adapter (google-genai) with a fake SDK client and
the SDK's real exception classes, retry policy, error normalization, and the
provider factory. No network calls are made.
"""

from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

import src.llm.gemini_provider as gemini_module
from src.llm import (
    LLMAuthenticationError,
    LLMClient,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRequest,
    LLMRequestError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
    RetryPolicy,
    call_with_retry,
)

SECRET = "AIza-should-never-appear"


def _api_error(cls, code, status):
    return cls(code, {"error": {"code": code, "status": status, "message": f"provider detail {SECRET}"}})


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def generate_content_stream(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        while self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            yield outcome


def _response(text='{"ok": true}', prompt=10, completion=5, total=15, model_version="gemini-x-001"):
    usage = SimpleNamespace(prompt_token_count=prompt, candidates_token_count=completion, total_token_count=total)
    return SimpleNamespace(text=text, usage_metadata=usage, model_version=model_version)


def _provider(outcomes, **kwargs):
    models = FakeModels(outcomes)
    provider = gemini_module.GeminiProvider(
        api_key="",
        model_name="gemini-test",
        client=SimpleNamespace(models=models),
        retry_policy=kwargs.pop("retry_policy", RetryPolicy(max_attempts=3, initial_delay_seconds=0)),
        sleep=lambda s: None,
        **kwargs,
    )
    return provider, models


# ── Success paths ────────────────────────────────────────────────────────────


def test_complete_returns_text_usage_and_model_metadata():
    provider, models = _provider([_response()])
    result = provider.complete(LLMRequest(prompt="hello", system_instruction="be terse", temperature=0.1))

    assert result.text == '{"ok": true}'
    assert result.provider == "gemini"
    assert result.model == "gemini-x-001"
    assert (result.usage.prompt_tokens, result.usage.completion_tokens, result.usage.total_tokens) == (10, 5, 15)
    config = models.calls[0]["config"]
    assert config.system_instruction == "be terse"
    assert config.temperature == 0.1


def test_stream_preserves_deltas_and_cumulative_usage():
    provider, models = _provider([_response("First "), _response("second.")])
    responses = list(provider.stream(LLMRequest(prompt="x", max_output_tokens=100)))
    assert [r.text for r in responses] == ["First ", "second."]
    assert responses[-1].usage.total_tokens == 15
    assert len(models.calls) == 1 and models.calls[0]["config"].max_output_tokens == 100


def test_stream_failure_is_normalized_and_never_retried():
    error = _api_error(genai_errors.ServerError, 503, "UNAVAILABLE")
    provider, models = _provider([_response("Partial"), error])
    stream = provider.stream(LLMRequest(prompt="x"))
    assert next(stream).text == "Partial"
    with pytest.raises(LLMUnavailableError) as exc:
        next(stream)
    assert SECRET not in str(exc.value) and len(models.calls) == 1


def test_json_schema_requests_json_mode_and_embeds_schema_by_default():
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    provider, models = _provider([_response()])
    provider.complete(LLMRequest(prompt="p", json_schema=schema))

    call = models.calls[0]
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_json_schema is None  # native enforcement is opt-in
    assert '"ok"' in call["contents"]


def test_native_json_schema_is_sent_when_enabled():
    schema = {"type": "object"}
    provider, models = _provider([_response()], native_json_schema=True)
    provider.complete(LLMRequest(prompt="p", json_schema=schema))
    assert models.calls[0]["config"].response_json_schema == schema
    assert models.calls[0]["contents"] == "p"


def test_legacy_generate_returns_plain_text():
    provider, _ = _provider([_response(text="  plain  ")])
    assert provider.generate("hi") == "plain"


def test_timeout_is_passed_to_the_sdk_in_milliseconds(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            captured["api_key"] = api_key
            captured["timeout"] = http_options.timeout
            self.models = FakeModels([])

    monkeypatch.setattr(gemini_module.genai, "Client", FakeClient)
    gemini_module.GeminiProvider(api_key="k", model_name="m", timeout_seconds=12.5)
    assert captured == {"api_key": "k", "timeout": 12500}


# ── Error normalization ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "error,expected",
    [
        (_api_error(genai_errors.ClientError, 429, "RESOURCE_EXHAUSTED"), LLMRateLimitError),
        (_api_error(genai_errors.ClientError, 401, "UNAUTHENTICATED"), LLMAuthenticationError),
        (_api_error(genai_errors.ClientError, 403, "PERMISSION_DENIED"), LLMAuthenticationError),
        (_api_error(genai_errors.ClientError, 400, "INVALID_ARGUMENT"), LLMRequestError),
        (_api_error(genai_errors.ServerError, 503, "UNAVAILABLE"), LLMUnavailableError),
        (_api_error(genai_errors.ServerError, 504, "DEADLINE_EXCEEDED"), LLMTimeoutError),
        (TimeoutError("read timed out"), LLMTimeoutError),
        (ConnectionError("reset"), LLMUnavailableError),
    ],
)
def test_sdk_errors_are_normalized_without_leaking_details(error, expected):
    provider, _ = _provider([error, error, error], retry_policy=RetryPolicy(max_attempts=1))
    with pytest.raises(expected) as exc:
        provider.complete(LLMRequest(prompt="p"))
    assert SECRET not in str(exc.value)
    assert exc.value.__cause__ is None


def test_transient_errors_are_retried_then_succeed():
    rate_limited = _api_error(genai_errors.ClientError, 429, "RESOURCE_EXHAUSTED")
    provider, models = _provider([rate_limited, _api_error(genai_errors.ServerError, 500, "INTERNAL"), _response()])
    assert provider.complete(LLMRequest(prompt="p")).text == '{"ok": true}'
    assert len(models.calls) == 3


def test_retry_exhaustion_raises_last_error_after_max_attempts():
    unavailable = _api_error(genai_errors.ServerError, 503, "UNAVAILABLE")
    provider, models = _provider([unavailable] * 5)
    with pytest.raises(LLMUnavailableError):
        provider.complete(LLMRequest(prompt="p"))
    assert len(models.calls) == 3


def test_non_retryable_errors_are_not_retried():
    provider, models = _provider([_api_error(genai_errors.ClientError, 400, "INVALID_ARGUMENT"), _response()])
    with pytest.raises(LLMRequestError):
        provider.complete(LLMRequest(prompt="p"))
    assert len(models.calls) == 1


@pytest.mark.parametrize("text", [None, "", "   "])
def test_empty_or_blocked_response_is_an_error_not_success(text):
    provider, _ = _provider([_response(text=text)])
    with pytest.raises(LLMResponseError):
        provider.complete(LLMRequest(prompt="p"))


def test_missing_api_key_is_a_configuration_error():
    with pytest.raises(LLMConfigurationError):
        gemini_module.GeminiProvider(api_key="", model_name="m")


def test_non_positive_timeout_is_rejected():
    with pytest.raises(ValueError):
        gemini_module.GeminiProvider(api_key="k", model_name="m", timeout_seconds=0, client=object())


# ── Retry policy ─────────────────────────────────────────────────────────────


def test_retry_policy_backoff_is_exponential_and_capped():
    policy = RetryPolicy(max_attempts=5, initial_delay_seconds=1, max_delay_seconds=3, multiplier=2)
    assert [policy.delay_for(a) for a in (1, 2, 3, 4)] == [1, 2, 3, 3]


def test_call_with_retry_sleeps_between_attempts_only():
    sleeps, calls = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise LLMTimeoutError("t")
        return "done"

    assert call_with_retry(flaky, RetryPolicy(max_attempts=3, initial_delay_seconds=0.5), sleep=sleeps.append) == "done"
    assert sleeps == [0.5, 1.0]


def test_retry_policy_rejects_zero_attempts():
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)


# ── Factory and default adapter ──────────────────────────────────────────────


@pytest.fixture
def settings_env(monkeypatch):
    from src import config as config_module
    from src.llm import factory

    def _apply(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        config_module.get_settings.cache_clear()
        factory.get_provider.cache_clear()

    yield _apply
    config_module.get_settings.cache_clear()
    factory.get_provider.cache_clear()


def test_factory_builds_single_attempt_gemini_with_configured_timeout(settings_env, monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            captured["timeout"] = http_options.timeout
            self.models = FakeModels([])

    monkeypatch.setattr(gemini_module.genai, "Client", FakeClient)
    settings_env(LLM_PROVIDER="gemini", LLM_REQUEST_TIMEOUT_SECONDS="7", LLM_MAX_ATTEMPTS="2")
    from src.llm import get_provider

    client = get_provider()
    assert captured["timeout"] == 7000
    # One HTTP attempt per call: retries belong to MeteredLLMClient so each is metered.
    assert client.retry_policy.max_attempts == 1


def test_factory_rejects_unsupported_provider(settings_env):
    settings_env(LLM_PROVIDER="made-up")
    from src.llm import get_provider

    with pytest.raises(LLMConfigurationError):
        get_provider()


def test_default_complete_adapts_generate_only_clients():
    class Echo(LLMClient):
        provider_name, model_name = "fake", "fake-1"

        def generate(self, prompt):
            return prompt

    result = Echo().complete(LLMRequest(prompt="P", system_instruction="S", json_schema={"type": "object"}))
    assert result.text.startswith("S\n\nP")
    assert '"type":"object"' in result.text
    assert (result.provider, result.model) == ("fake", "fake-1")
