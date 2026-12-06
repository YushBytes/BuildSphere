"""
Bench evaluators (Phase 12): deterministic scoring, configured-mode generation wiring, failure handling and negative
controls. No network: configured mode is driven by a deterministic LLM double.
"""

import json

import pytest

from src.bench import service
from src.bench.evaluators import AI_KINDS, EvalContext, EvaluationError, run_task
from tests.conftest import FakeLLMClient


@pytest.fixture(scope="module")
def tasks() -> list[dict]:
    return service.load_dataset(service.DATASETS / "core-1.0.0.json")["tasks"]


def test_scoring_is_deterministic_across_repeated_evaluations(tasks):
    first = [run_task(t, EvalContext(mode="scripted")) for t in tasks]
    second = [run_task(t, EvalContext(mode="scripted")) for t in tasks]
    digest = [(o.passed, o.score, json.dumps(o.metrics, sort_keys=True)) for o in first]
    assert digest == [(o.passed, o.score, json.dumps(o.metrics, sort_keys=True)) for o in second]


def test_every_category_has_a_deterministic_or_rubric_evaluator(tasks):
    assert len({t["category"] for t in tasks}) == 20
    assert all(t["evaluation_method"] in ("deterministic", "rubric") for t in tasks)
    assert {t["kind"] for t in tasks if t["evaluation_method"] == "rubric"} <= AI_KINDS  # rubric only for AI artifacts


def test_configured_mode_generates_through_the_provider_and_scores_the_same(tasks):
    for t in [t for t in tasks if t["kind"] in AI_KINDS and not t["scripted_only"]]:
        response = json.dumps(t["input"]["scripted_response"])
        llm = FakeLLMClient(generate_fn=lambda prompt, r=response: r)
        configured = run_task(t, EvalContext(mode="configured", llm_factory=lambda llm=llm: llm))
        scripted = run_task(t, EvalContext(mode="scripted"))
        assert (configured.passed, configured.score) == (scripted.passed, scripted.score), t["key"]
        assert llm.prompts_seen, t["key"]  # the real Intelligence prompt was sent to the provider
        assert configured.provider != "scripted-reference"


def test_provider_failures_are_errors_never_scores(tasks):
    task = next(t for t in tasks if t["key"] == "req-fitslot")

    def broken(prompt: str) -> str:
        raise TimeoutError("provider timed out")

    with pytest.raises(EvaluationError) as exc:
        run_task(task, EvalContext(mode="configured", llm_factory=lambda: FakeLLMClient(generate_fn=broken)))
    assert exc.value.category == "generation_failed"
    with pytest.raises(EvaluationError):
        run_task(task, EvalContext(mode="configured", llm_factory=None))
    garbage = FakeLLMClient(generate_fn=lambda p: "not json at all")
    with pytest.raises(EvaluationError):
        run_task(task, EvalContext(mode="configured", llm_factory=lambda: garbage))


def test_negative_controls_pass_only_when_the_flawed_input_is_rejected(tasks):
    control = next(t for t in tasks if t["key"] == "req-fitslot-negative-control")
    detected = run_task(control, EvalContext(mode="scripted"))
    assert detected.passed and detected.metrics["evaluator_rejected_flawed_input"]
    # Wrapping a CORRECT input as a negative control must fail: the scorer accepted it, so nothing was detected.
    correct = next(t for t in tasks if t["key"] == "req-fitslot")
    outcome = run_task({**correct, "control": "negative"}, EvalContext(mode="scripted"))
    assert not outcome.passed and outcome.failure_category == "control_not_detected"


def test_dataset_contains_no_credential_shaped_strings():
    raw = (service.DATASETS / "core-1.0.0.json").read_text(encoding="utf-8")
    assert "ghp_" not in raw and "AKIA" not in raw and "BEGIN PRIVATE KEY" not in raw
