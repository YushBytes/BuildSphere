"""Structured generation: validation, bounded repair, no silent success, no output leakage."""

import pytest

from src.intelligence.contracts.v1 import FeasibilityReport, RequirementSet
from src.intelligence.engine import generate_structured
from src.intelligence.errors import IntelligenceOutputError
from src.llm import LLMRateLimitError, LLMTimeoutError

from .fixtures import ScriptedLLM, output

MARKER = "RAW_MODEL_OUTPUT_d41d8"


def _run(llm, model_cls=RequirementSet, task="requirements", **kwargs):
    return generate_structured(
        llm, task=task, model_cls=model_cls, system_instruction="sys", prompt=f"TASK: {task}\nbody", **kwargs
    )


def test_valid_output_on_first_attempt():
    llm = ScriptedLLM()
    result = _run(llm)
    assert isinstance(result.value, RequirementSet)
    assert (result.attempts, result.provider, result.model) == (1, "fake", "fake-model-1")
    assert len(llm.tasks) == 1


def test_markdown_fenced_json_is_accepted():
    import json

    llm = ScriptedLLM({"requirements": ["```json\n" + json.dumps(output("requirements")) + "\n```"]})
    assert _run(llm).attempts == 1


def test_invalid_json_is_repaired_once_with_issues_but_without_echoing_output():
    llm = ScriptedLLM({"requirements": [f"not json {MARKER}", output("requirements")]})
    result = _run(llm)
    assert result.attempts == 2
    repair_prompt = llm.prompts[1]
    assert "rejected by validation" in repair_prompt
    assert "not valid JSON" in repair_prompt
    assert MARKER not in repair_prompt


def test_schema_violations_after_repair_raise_without_leaking_output():
    bad = output("requirements")
    bad["requirements"][0]["id"] = "NFR-001"  # wrong prefix
    bad["summary"] = MARKER
    llm = ScriptedLLM({"requirements": [bad, bad]})
    with pytest.raises(IntelligenceOutputError) as exc:
        _run(llm)
    assert len(llm.tasks) == 2  # one repair, never more
    assert exc.value.issues and "prefix" in " ".join(exc.value.issues)
    assert MARKER not in str(exc.value) and MARKER not in " ".join(exc.value.issues)


def test_domain_check_failure_triggers_repair_and_then_fails():
    llm = ScriptedLLM()
    with pytest.raises(IntelligenceOutputError) as exc:
        _run(
            llm,
            model_cls=FeasibilityReport,
            task="feasibility",
            domain_check=lambda v: ["references unknown ids: FR-9"],
        )
    assert len(llm.tasks) == 2
    assert "FR-9" in exc.value.issues[0]


@pytest.mark.parametrize("text", ['["a", "list"]', "", "null", "42"])
def test_non_object_responses_are_rejected(text):
    with pytest.raises(IntelligenceOutputError):
        _run(ScriptedLLM({"requirements": [text]}))


@pytest.mark.parametrize("error", [LLMTimeoutError("t"), LLMRateLimitError("r")])
def test_provider_errors_propagate_unchanged(error):
    with pytest.raises(type(error)):
        _run(ScriptedLLM({"requirements": [error]}))


def test_request_carries_system_instruction_and_schema():
    seen = {}

    class Capture(ScriptedLLM):
        def complete(self, request):
            seen["request"] = request
            return super().complete(request)

    _run(Capture())
    assert seen["request"].system_instruction == "sys"
    assert seen["request"].json_schema["title"] == "RequirementSet"
