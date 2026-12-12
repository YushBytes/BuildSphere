"""Reuse BuildSphere Bench for recorded-draft guardrails, separately from real model evaluations."""

import copy

from src.bench import service
from src.bench.evaluators import EvalContext, run_task

from .test_bench import auth, finish, registry  # noqa: F401


def test_understanding_cases_are_deterministic_and_not_claimed_as_model_quality():
    dataset = service.load_dataset(service.DATASETS / "understanding-1.0.0.json")
    assert len(dataset["tasks"]) == 19
    for task in dataset["tasks"]:
        first = run_task(task, EvalContext(mode="scripted"))
        second = run_task(task, EvalContext(mode="scripted"))
        assert first.passed, (task["key"], first.failed_assertions)
        assert first == second
        assert first.provider_attempts == 0
        assert "not a live-model" in first.metrics["score_basis"]


def test_grounding_negative_control_catches_a_flawed_acceptance_expectation():
    dataset = service.load_dataset(service.DATASETS / "understanding-1.0.0.json")
    forged = copy.deepcopy(next(task for task in dataset["tasks"] if task["key"] == "forged-citation"))
    forged["expected"]["rejected"] = False
    assert run_task(forged, EvalContext(mode="scripted")).passed is False
    forged["control"] = "negative"
    assert run_task(forged, EvalContext(mode="scripted")).passed is True


def test_understanding_suite_runs_through_existing_boom_and_report_contract(client, project, user, registry):  # noqa: F811
    started = client.post(
        f"/v1/projects/{project.id}/bench/runs",
        headers=auth(user.id),
        json={
            "suite_key": "understanding",
            "suite_version": "1.0.0",
            "provider_mode": "scripted",
            "label": "guardrail verification",
        },
    )
    assert started.status_code == 202, started.text
    run = finish(client, registry, project, user, started.json())
    assert run["status"] == "completed"
    assert run["totals"]["summary"]["passed"] == 19
    assert run["totals"]["summary"]["errors"] == 0
