"""
Deterministic fake provider (LLM_PROVIDER=fake). Development and test only:
configuration refuses it when ENVIRONMENT=production.

It answers agent steps from a JSON script (FAKE_LLM_SCRIPT), keyed by the
agent id in the runtime's "AGENT: <id>@<version>" prompt line and indexed by
the "STEP: <n>" line (the last entry repeats). It never makes network calls.
It still goes through MeteredLLMClient, so every fake attempt is reserved
and settled in the usage ledger exactly like a real one.

Script format: {"<agent_id>": [<step response object>, ...], ...}
"""

import json
import re
from typing import Any

from .base import LLMClient, LLMRequest, LLMResponse, TokenUsage
from .errors import LLMConfigurationError

_AGENT = re.compile(r"^AGENT: ([a-z0-9_.]+)@\d+$", re.MULTILINE)
_STEP = re.compile(r"^STEP: (\d+) of \d+$", re.MULTILINE)


class FakeProvider(LLMClient):
    provider_name = "fake"
    model_name = "fake-deterministic-1"

    def __init__(self, script: str | dict[str, list[Any]]):
        try:
            data = json.loads(script) if isinstance(script, str) else script
        except ValueError:
            raise LLMConfigurationError("FAKE_LLM_SCRIPT is not valid JSON") from None
        if not isinstance(data, dict) or not all(isinstance(v, list) and v for v in data.values()):
            raise LLMConfigurationError("FAKE_LLM_SCRIPT must map agent ids to non-empty lists")
        self.script: dict[str, list[Any]] = data

    def generate(self, prompt: str) -> str:
        return self.complete(LLMRequest(prompt=prompt)).text

    def complete(self, request: LLMRequest) -> LLMResponse:
        agent = _AGENT.search(request.prompt)
        step = _STEP.search(request.prompt)
        if agent is None or step is None or agent.group(1) not in self.script:
            raise LLMConfigurationError("the fake provider has no script for this request")
        responses = self.script[agent.group(1)]
        item = responses[min(int(step.group(1)), len(responses)) - 1]
        text = item if isinstance(item, str) else json.dumps(item)
        usage = TokenUsage(prompt_tokens=len(request.prompt) // 4, completion_tokens=len(text) // 4)
        usage = TokenUsage(
            usage.prompt_tokens, usage.completion_tokens, (usage.prompt_tokens or 0) + (usage.completion_tokens or 0)
        )
        return LLMResponse(text=text, provider=self.provider_name, model=self.model_name, usage=usage)
