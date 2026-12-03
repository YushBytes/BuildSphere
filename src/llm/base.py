from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
import json


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


@dataclass(frozen=True)
class LLMRequest:
    """
    A provider-independent generation request.

    `json_schema`, when set, asks for a JSON response conforming to that
    schema. Providers may or may not enforce it natively; callers MUST still
    validate the returned text themselves.
    """

    prompt: str
    system_instruction: Optional[str] = None
    json_schema: Optional[Dict[str, Any]] = None
    temperature: Optional[float] = None
    max_output_tokens: Optional[int] = None


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: Optional[TokenUsage] = None
    latency_ms: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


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
