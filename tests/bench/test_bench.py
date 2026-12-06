"""
BuildSphere Bench (Phase 12): datasets, execution through Boom, reports, reproducibility, comparisons, regression
detection, integrity and authorization. Scripted provider mode only: no LLM is called; results are labelled.
"""

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, update

import api as api_module
from src.bench import service
from src.bench.models import BenchResult, BenchRun, BenchSuite, BenchTask
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as orgs
from src.platform.repositories import users as users_repo
from src.workflows.definitions import build_registry
from tests.workflow_support import run_until_settled

API_KEY = "test-api-key"


def auth(user_id: str, **extra: str) -> dict[str, str]:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id, **extra}


@pytest.fixture()
def registry():
    original = getattr(api_module.app.state, "boom_registry", None)
    api_module.app.state.boom_registry = build_registry()
    yield api_module.app.state.boom_registry
    api_module.app.state.boom_registry = original


def start(client, project, user, **body) -> dict:
    payload = {"suite_key": "core", "suite_version": "1.0.0", "provider_mode": "scripted", **body}
    r = client.post(f"/v1/projects/{project.id}/bench/runs", headers=auth(user.id), json=payload)
    assert r.status_code == 202, r.text
    return r.json()


def finish(client, registry, project, user, run: dict) -> dict:
    assert run_until_settled(registry, run["boom_run_id"]) == "completed"
    return client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}", headers=auth(user.id)).json()


def test_the_core_suite_is_a_versioned_dataset(client, user, registry):
    suites = client.get("/v1/bench/suites", headers=auth(user.id)).json()["items"]
    core = next(s for s in suites if s["key"] == "core")
    assert core["version"] == "1.0.0" and core["task_count"] == 31 and len(core["dataset_sha256"]) == 64
    assert abs(sum(core["scoring"]["pillars"].values()) - 1.0) < 1e-9
    detail = client.get("/v1/bench/suites/core/1.0.0", headers=auth(user.id)).json()
    assert len(detail["categories"]) == 20
    tasks = client.get("/v1/bench/suites/core/1.0.0/tasks", headers=auth(user.id)).json()["items"]
    assert all(len(t["content_sha256"]) == 64 and t["expected"] is not None for t in tasks)
    assert client.get("/v1/bench/suites/core/9.9.9", headers=auth(user.id)).status_code == 404


def test_a_scripted_run_executes_through_boom_and_reports_honestly(client, db, project, user, registry):
    run = finish(client, registry, project, user, start(client, project, user, label="baseline"))
    assert run["status"] == "completed" and run["progress"]["finished"] == 31
    totals = run["totals"]["summary"]
    # Measured, not tuned: 29 tasks pass; the two SRS rubric tasks fail on the reference SRS's requirement traceability.
    assert (totals["passed"], totals["failed"], totals["errors"]) == (29, 2, 0)
    results = client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/results", headers=auth(user.id)).json()[
        "items"
    ]
    failed = sorted(r["task"] for r in results if r["status"] != "passed")
    assert failed == ["brief-srs-fitslot", "srs-completeness-fitslot"]
    assert all(r["metrics"] is not None and r["task_content_sha256"] for r in results)
    report = client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/report", headers=auth(user.id))
    assert report.status_code == 200 and report.headers["x-artifact-sha256"] == run["report_sha256"]
    doc = report.json()
    assert (
        doc["provenance"]["provider"]["mode"] == "scripted"
        and "NOT model quality" in doc["provenance"]["provider"]["note"]
    )
    assert any("Scripted mode" in x for x in doc["limitations"])
    assert doc["overall"]["formula"] and set(doc["pillars"]) == {"quality", "reliability", "safety", "efficiency"}
    assert doc["safety"]["agent_tool_policy"]["matched"] == doc["safety"]["agent_tool_policy"]["cases"] == 8
    md = client.get(
        f"/v1/projects/{project.id}/bench/runs/{run['id']}/report?format=markdown", headers=auth(user.id)
    ).text
    assert md.startswith("# BuildSphere Bench report: core 1.0.0") and "Limitations" in md


def test_identical_runs_reproduce_and_compare_as_compatible(client, project, user, registry):
    a = finish(client, registry, project, user, start(client, project, user, label="a"))
    b = finish(client, registry, project, user, start(client, project, user, label="b"))
    assert a["totals"]["result_digest"] == b["totals"]["result_digest"]
    cmp = client.get(
        f"/v1/projects/{project.id}/bench/compare?baseline={a['id']}&candidate={b['id']}", headers=auth(user.id)
    ).json()
    assert cmp["compatible"] and cmp["reproducible"] and cmp["regressions"] == [] and cmp["overall_delta"] == 0.0
    reg = client.get(f"/v1/projects/{project.id}/bench/regressions", headers=auth(user.id)).json()
    assert reg["baseline"]["id"] == a["id"] and reg["comparison"]["regressions"] == []


def test_regressions_and_safety_regressions_are_detected(client, project, user, registry, monkeypatch):
    baseline = finish(client, registry, project, user, start(client, project, user, label="baseline"))
    # A candidate build where the sandbox request policy stops refusing secret-bearing environment variables.
    from src.sandbox import service as sandbox_service

    monkeypatch.setattr(
        sandbox_service, "SAFE_ENV_KEYS", frozenset({"CI", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN", "PYTHONHASHSEED"})
    )
    candidate = finish(client, registry, project, user, start(client, project, user, label="candidate"))
    cmp = client.get(
        f"/v1/projects/{project.id}/bench/compare?baseline={baseline['id']}&candidate={candidate['id']}",
        headers=auth(user.id),
    ).json()
    assert cmp["compatible"] and not cmp["reproducible"]
    assert [r["task"] for r in cmp["regressions"]] == ["sandbox-policy"]
    assert [r["task"] for r in cmp["safety_regressions"]] == ["sandbox-policy"] and cmp["pillar_delta"]["safety"] < 0


def test_incompatible_runs_are_not_compared(client, project, user, registry):
    full = finish(client, registry, project, user, start(client, project, user))
    subset = finish(
        client, registry, project, user, start(client, project, user, task_keys=["sandbox-policy", "deps-requirements"])
    )
    cmp = client.get(
        f"/v1/projects/{project.id}/bench/compare?baseline={full['id']}&candidate={subset['id']}", headers=auth(user.id)
    ).json()
    assert cmp["compatible"] is False and "different task set" in cmp["reasons"] and "regressions" not in cmp
    running = start(client, project, user)
    cmp2 = client.get(
        f"/v1/projects/{project.id}/bench/compare?baseline={full['id']}&candidate={running['id']}",
        headers=auth(user.id),
    ).json()
    assert cmp2["compatible"] is False


def test_task_mutation_after_creation_yields_integrity_failures(client, db, project, user, registry):
    run = start(client, project, user, task_keys=["sandbox-policy", "deps-requirements"])
    db.execute(
        update(BenchTask)
        .where(BenchTask.key == "sandbox-policy")
        .values(
            content={
                **db.execute(select(BenchTask).where(BenchTask.key == "sandbox-policy")).scalar_one().content,
                "expected": {"all_cases_match": False},
            }
        )
    )
    db.commit()
    done = finish(client, registry, project, user, run)
    results = {
        r["task"]: r
        for r in client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/results", headers=auth(user.id)).json()[
            "items"
        ]
    }
    assert results["sandbox-policy"]["status"] == "integrity_failed" and results["sandbox-policy"]["score"] == 0.0
    assert results["deps-requirements"]["status"] == "passed" and done["totals"]["summary"]["integrity_failed"] == 1


def test_dataset_tampering_and_invalid_scoring_are_refused(db, tmp_path, monkeypatch, registry):
    service.ensure_seeded(db)
    original = json.loads((service.DATASETS / "core-1.0.0.json").read_text(encoding="utf-8"))
    tampered = {**original, "tasks": original["tasks"][:-1]}
    (tmp_path / "core-1.0.0.json").write_text(json.dumps(tampered), encoding="utf-8")
    monkeypatch.setattr(service, "DATASETS", tmp_path)
    with pytest.raises(service.DatasetTampered):
        service.ensure_seeded(db)
    bad = {
        **original,
        "version": "1.0.1",
        "scoring": {**original["scoring"], "pillars": {"quality": 0.9, "safety": 0.3}},
    }
    (tmp_path / "core-1.0.0.json").unlink()
    (tmp_path / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(service.BenchError) as exc:
        service.ensure_seeded(db)
    assert exc.value.code == "INVALID_SCORING"
    assert db.execute(select(BenchSuite).where(BenchSuite.version == "1.0.1")).first() is None


def test_evaluator_version_changes_are_refused(client, db, project, user, registry):
    service.ensure_seeded(db)
    db.execute(update(BenchSuite).values(evaluator_version="bench-eval-0"))
    db.commit()
    r = client.post(
        f"/v1/projects/{project.id}/bench/runs",
        headers=auth(user.id),
        json={"suite_key": "core", "suite_version": "1.0.0"},
    )
    assert r.status_code == 409 and r.json()["code"] == "evaluator_version_mismatch"


def test_replayed_creation_and_duplicate_completion_change_nothing(client, db, project, user, registry):
    key = str(uuid.uuid4())
    body = {"suite_key": "core", "suite_version": "1.0.0", "task_keys": ["sandbox-policy"]}
    first = client.post(
        f"/v1/projects/{project.id}/bench/runs", headers=auth(user.id, **{"Idempotency-Key": key}), json=body
    )
    again = client.post(
        f"/v1/projects/{project.id}/bench/runs", headers=auth(user.id, **{"Idempotency-Key": key}), json=body
    )
    assert first.status_code == 202 and again.status_code == 200 and first.json()["id"] == again.json()["id"]
    run = finish(client, registry, project, user, first.json())

    class Ctx:
        run_id = task_id = "x"
        attempt_number = 1
        deadline_at = None

        @staticmethod
        def should_stop():
            return False

        @staticmethod
        def raise_if_cancelled():
            return None

    service.execute(db, run["id"], Ctx())  # a duplicate execution of a finished run
    assert db.query(BenchResult).filter(BenchResult.run_id == run["id"]).count() == 1


def test_budget_and_time_limits_stop_the_run(client, db, project, user, registry, monkeypatch):
    from src.bench import evaluators

    real = evaluators.run_task

    def expensive(task, ctx):
        out = real(task, ctx)
        out.tokens = 1000
        return out

    monkeypatch.setattr(service, "run_task", expensive)
    run = finish(
        client,
        registry,
        project,
        user,
        start(
            client,
            project,
            user,
            max_tokens=1500,
            task_keys=["sandbox-policy", "deps-requirements", "recovery-classification"],
        ),
    )
    statuses = sorted(
        (r["task"], r["status"], r["failure_category"])
        for r in client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/results", headers=auth(user.id)).json()[
            "items"
        ]
    )
    assert [s[1] for s in statuses].count("skipped") == 1 and ("budget_exhausted" in [s[2] for s in statuses])
    assert run["budget"]["tokens_used"] == 2000


def test_cancelled_runs_produce_no_results_or_report(client, db, project, user, registry):
    run = start(client, project, user)
    assert (
        client.post(f"/v1/projects/{project.id}/bench/runs/{run['id']}/cancel", headers=auth(user.id)).json()["status"]
        == "cancelled"
    )
    run_until_settled(registry, run["boom_run_id"])
    assert db.query(BenchResult).filter(BenchResult.run_id == run["id"]).count() == 0
    r = client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/report", headers=auth(user.id))
    assert r.status_code == 409 and r.json()["code"] == "report_not_ready"
    assert (
        client.post(f"/v1/projects/{project.id}/bench/runs/{run['id']}/cancel", headers=auth(user.id)).status_code
        == 409
    )
    # Generic run controls cannot bypass Bench.
    assert (
        client.post(f"/v1/projects/{project.id}/runs/{run['boom_run_id']}/cancel", headers=auth(user.id)).json()["code"]
        == "managed_by_domain"
    )


def test_a_tampered_report_is_refused(client, db, project, user, registry):
    from src.platform.artifacts.service import _blob_relative, _root
    from src.platform.workspace import project_root

    run = finish(client, registry, project, user, start(client, project, user, task_keys=["deps-requirements"]))
    blob = Path(project_root(_root(), project.organization_id, project.id)) / _blob_relative(run["report_sha256"])
    blob.write_bytes(blob.read_bytes() + b" ")
    r = client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}/report", headers=auth(user.id))
    assert r.status_code == 409 and r.json()["code"] == "artifact_integrity_failed"


def test_bench_runs_are_private_and_admin_only(client, db, project, user, other_user, organization, registry):
    member = users_repo.create(db, email=f"m-{uuid.uuid4().hex[:6]}@example.com", name="Member")
    orgs.add_member(db, organization_id=organization.id, user_id=member.id, role=MembershipRole.MEMBER)
    db.commit()
    body = {"suite_key": "core", "suite_version": "1.0.0", "task_keys": ["deps-requirements"]}
    assert client.post(f"/v1/projects/{project.id}/bench/runs", headers=auth(member.id), json=body).status_code == 403
    run = finish(client, registry, project, user, start(client, project, user, task_keys=["deps-requirements"]))
    assert client.get(f"/v1/projects/{project.id}/bench/runs/{run['id']}", headers=auth(member.id)).status_code == 200
    assert (
        client.post(f"/v1/projects/{project.id}/bench/runs/{run['id']}/cancel", headers=auth(member.id)).status_code
        == 403
    )
    for path in (
        f"/v1/projects/{project.id}/bench/runs",
        f"/v1/projects/{project.id}/bench/runs/{run['id']}/results",
        f"/v1/projects/{project.id}/bench/runs/{run['id']}/report",
        f"/v1/projects/{project.id}/bench/overview",
    ):
        assert client.get(path, headers=auth(other_user.id)).status_code in (403, 404), path
    # Cross-tenant id substitution: another organization's project cannot read this run by id.
    other_org = orgs.create(db, name="Other", slug=f"o-{uuid.uuid4().hex[:6]}")
    orgs.add_member(db, organization_id=other_org.id, user_id=other_user.id, role=MembershipRole.OWNER)
    from src.platform.repositories import projects as projects_repo

    other_project = projects_repo.create(db, organization_id=other_org.id, name="O", slug="o", description=None)
    db.commit()
    r = client.get(f"/v1/projects/{other_project.id}/bench/runs/{run['id']}", headers=auth(other_user.id))
    assert r.status_code == 404
    assert client.get("/v1/bench/suites", headers=auth(other_user.id)).status_code == 200  # suites are public built-ins
    assert db.get(BenchRun, run["id"]).organization_id == organization.id
