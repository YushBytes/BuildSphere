"""LLM calls must carry a request timeout (no live provider call is made here)."""
import pytest

import src.llm.gemini_provider as gemini_module


class _FakeModel:
    def __init__(self, name):
        self.calls = []

    def generate_content(self, prompt, **kwargs):
        self.calls.append(kwargs)

        class _Response:
            text = " ok "
        return _Response()


@pytest.fixture
def fake_genai(monkeypatch):
    monkeypatch.setattr(gemini_module.genai, "configure", lambda **kwargs: None)
    monkeypatch.setattr(gemini_module.genai, "GenerativeModel", _FakeModel)


def test_gemini_provider_passes_request_timeout(fake_genai):
    provider = gemini_module.GeminiProvider(api_key="k", model_name="m", timeout_seconds=12.5)
    assert provider.generate("hi") == "ok"
    assert provider._model.calls == [{"request_options": {"timeout": 12.5}}]


def test_gemini_provider_rejects_non_positive_timeout(fake_genai):
    with pytest.raises(ValueError):
        gemini_module.GeminiProvider(api_key="k", model_name="m", timeout_seconds=0)


def test_shared_client_uses_configured_timeout(fake_genai, monkeypatch):
    from src import config as config_module

    monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "7")
    config_module.get_settings.cache_clear()
    gemini_module.get_llm_client.cache_clear()
    try:
        client = gemini_module.get_llm_client()
        client.generate("hi")
        assert client._model.calls[-1] == {"request_options": {"timeout": 7.0}}
    finally:
        gemini_module.get_llm_client.cache_clear()
        config_module.get_settings.cache_clear()
