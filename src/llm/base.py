import json
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class LLMRequest:
    """
    A provider-independent generation request.

    `json_schema`, when set, asks for a JSON response conforming to that
    schema. Providers may or may not enforce it natively; callers MUST still
    validate the returned text themselves.
    """

    prompt: str
    system_instruction: str | None = None
    json_schema: dict[str, Any] | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: TokenUsage | None = None
    latency_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class LLMClient(ABC):
    """
    Abstraction over a text-generation LLM provider.

    Callers depend only on this interface, not on a specific SDK, so the
    provider can be swapped (or mocked in tests) without touching business
    logic. Two entry points:

    - `generate(prompt) -> str`: plain text, used by the original intent
      parser / Figma classifier / advisor.
    - `complete(LLMRequest) -> LLMResponse`: structured requests with system
      instructions, JSON output, and usage metadata, used by Intelligence.

    Real providers implement `complete()` natively. The default `complete()`
    below adapts any client that only implements `generate()` (such as a
    deterministic test double).
    """

    provider_name: str = "unknown"
    model_name: str = "unknown"

    @abstractmethod
    def generate(self, prompt: str) -> str:
        """Send a prompt and return the raw text response."""
        raise NotImplementedError

    def complete(self, request: LLMRequest) -> LLMResponse:
        parts = []
        if request.system_instruction:
            parts.append(request.system_instruction)
        parts.append(request.prompt)
        if request.json_schema is not None:
            parts.append(
                "Respond with a single JSON object that conforms to this JSON Schema. "
                "Return only the JSON, with no markdown fences or commentary.\n"
                + json.dumps(request.json_schema, separators=(",", ":"))
            )
        text = self.generate("\n\n".join(parts))
        return LLMResponse(text=text, provider=self.provider_name, model=self.model_name)

    def stream(self, request: LLMRequest) -> Iterator[LLMResponse]:
        """Text deltas with cumulative usage when available. Adapters may return one complete response."""
        yield self.complete(request)
