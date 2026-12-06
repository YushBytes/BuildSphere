"""Captures BuildSphere Bench and readiness responses for the frontend (opt-in, Phase 12). Scripted mode only."""

import api as api_module
from src.workflows.definitions import build_registry
from tests.platform.conftest import client, db, organization, project, user  # noqa: F401
from tests.workflow_support import run_until_settled

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_bench_and_readiness(client, user, project):  # noqa: F811
    h = {"X-API-Key": "test-api-key", "X-User-Id": user.id}
    registry = build_registry()
    original = getattr(api_module.app.state, "boom_registry", None)
    api_module.app.state.boom_registry = registry
    try:
        p = f"/v1/projects/{project.id}/bench"
        save("bench_suites", client.get("/v1/bench/suites", headers=h))
        save("bench_suite", client.get("/v1/bench/suites/core/1.0.0", headers=h))
        ids = []
        for label in ("baseline", "candidate"):
            run = client.post(
                f"{p}/runs",
                headers=h,
                json={"suite_key": "core", "suite_version": "1.0.0", "provider_mode": "scripted", "label": label},
            ).json()
            assert run_until_settled(registry, run["boom_run_id"]) == "completed"
            ids.append(run["id"])
        save("bench_overview", client.get(f"{p}/overview", headers=h))
        save("bench_runs", client.get(f"{p}/runs", headers=h))
        save("bench_run", client.get(f"{p}/runs/{ids[1]}", headers=h))
        save("bench_results", client.get(f"{p}/runs/{ids[1]}/results", headers=h))
        save("bench_compare", client.get(f"{p}/compare?baseline={ids[0]}&candidate={ids[1]}", headers=h))
        subset = client.post(
            f"{p}/runs",
            headers=h,
            json={"suite_key": "core", "suite_version": "1.0.0", "task_keys": ["sandbox-policy"]},
        ).json()
        run_until_settled(registry, subset["boom_run_id"])
        save(
            "bench_compare_incompatible",
            client.get(f"{p}/compare?baseline={ids[0]}&candidate={subset['id']}", headers=h),
        )
        save("readiness", client.get("/platform/readiness", headers=h))
    finally:
        api_module.app.state.boom_registry = original
