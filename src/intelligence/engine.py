"""
Structured generation: turns an LLM call into a validated contract object
or a clear failure. Never converts invalid output into a success.

Pipeline per attempt:
  1. provider call (the provider applies its own bounded retry for
     transient errors: 429 / 5xx / timeouts);
  2. strict JSON parsing (a single object; markdown fences tolerated);
  3. Pydantic validation against the contract model (types, lengths,
     identifier formats, internal references);
  4. an optional domain check (e.g. references to the current requirement
     set).
If 2-4 fail, the model gets one repair attempt with the list of issues
(paths and constraint messages, never echoing its output). After that,
IntelligenceOutputError is raised.
"""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from src.llm import LLMClient, LLMRequest, LLMResponse

from .errors import IntelligenceOutputError

logger = logging.getLogger("buildsphere.intelligence.engine")

T = TypeVar("T", bound=BaseModel)
DomainCheck = Callable[[Any], list[str]]

MAX_REPAIR_ATTEMPTS = 1
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass
class GenerationResult(Generic[T]):
    value: T
    provider: str
    model: str
    usage: dict[str, int | None] | None = None
    attempts: int = 1
    warnings: list[str] = field(default_factory=list)


def _parse_json_object(text: str) -> dict[str, Any]:
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"response is not valid JSON (line {exc.lineno}, column {exc.colno})") from None
    if not isinstance(data, dict):
        raise ValueError("response must be a single JSON object")
    return data


def _summarize_validation_error(exc: ValidationError) -> list[str]:
    issues = []
    for err in exc.errors()[:15]:
        path = ".".join(str(p) for p in err.get("loc", ())) or "(root)"
        issues.append(f"{path}: {err.get('msg', 'invalid')}")
    return issues


def _usage_dict(response: LLMResponse) -> dict[str, int | None] | None:
    if response.usage is None:
        return None
    return {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
        "total_tokens": response.usage.total_tokens,
    }


def generate_structured(
    llm: LLMClient,
    *,
    task: str,
    model_cls: type[T],
    system_instruction: str,
    prompt: str,
    domain_check: DomainCheck | None = None,
    temperature: float = 0.2,
    max_output_tokens: int | None = None,
) -> GenerationResult[T]:
    schema = model_cls.model_json_schema()
    current_prompt = prompt
    issues: list[str] = []
    for attempt in range(1, MAX_REPAIR_ATTEMPTS + 2):
        response = llm.complete(
            LLMRequest(
                prompt=current_prompt,
                system_instruction=system_instruction,
                json_schema=schema,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
            )
        )
        try:
            value = model_cls.model_validate(_parse_json_object(response.text))
            issues = list(domain_check(value)) if domain_check else []
        except ValidationError as exc:
            value, issues = None, _summarize_validation_error(exc)
        except ValueError as exc:
            value, issues = None, [str(exc)]

        if value is not None and not issues:
            return GenerationResult(
                value=value,
                provider=response.provider,
                model=response.model,
                usage=_usage_dict(response),
                attempts=attempt,
            )

        logger.warning("Invalid %s output on attempt %d (%d issue(s))", task, attempt, len(issues))
        current_prompt = (
            f"{prompt}\n\n"
            "Your previous response was rejected by validation. Fix exactly these issues and return the "
            "complete corrected JSON object:\n- " + "\n- ".join(issues[:15])
        )
    raise IntelligenceOutputError(task, issues)
