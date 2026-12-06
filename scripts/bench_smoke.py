"""
Deterministic BuildSphere Bench smoke (Phase 12, CI). Runs the core suite twice in SCRIPTED mode against a
DISPOSABLE database (schema dropped and recreated), through Boom workers, and checks:

- both runs complete with no evaluator errors and no integrity failures;
- the result digests are identical (reproducibility);
- the comparison is compatible with no regressions.

Writes both JSON and Markdown reports to --out. Scripted results describe the scoring pipeline, not model quality.
    DATABASE_URL=sqlite:///./bench-smoke.db python scripts/bench_smoke.py --out bench-reports
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="bench-reports")
    args = parser.parse_args()
    if "DATABASE_URL" not in os.environ:
        print("Set DATABASE_URL to a DISPOSABLE database.")
        return 2
    os.environ.setdefault("API_KEY", "bench-smoke-key")
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("LLM_BUDGET_POLICY", "unrestricted")
    os.environ.setdefault("RATE_LIMIT_BACKEND", "disabled")
    import src.agents.models  # noqa: F401
    import src.bench.models  # noqa: F401
    import src.boom.engine.models  # noqa: F401
    import src.delivery.models  # noqa: F401
    import src.intelligence.models  # noqa: F401
    import src.platform.auth.models  # noqa: F401
    import src.platform.health  # noqa: F401
    import src.platform.ratelimit  # noqa: F401
    import src.platform.secrets.models  # noqa: F401
    import src.project_intel.models  # noqa: F401
    import src.quality.models  # noqa: F401
    import src.recovery.models  # noqa: F401
    import src.sandbox.models  # noqa: F401
    from src.bench import service
    from src.bench.models import BenchRun
    from src.boom.engine.models import WorkflowRun
    from src.boom.engine.worker import TaskWorker
    from src.platform.artifacts import service as artifacts
    from src.platform.database import Base, get_engine, get_session_factory
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations as orgs
    from src.platform.repositories import projects as projects_repo
    from src.platform.repositories import users as users_repo
    from src.workflows.definitions import build_registry

    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = get_session_factory()()
    user = users_repo.create(db, email="bench@example.com", name="Bench")
    org = orgs.create(db, name="Bench", slug=f"bench-{uuid.uuid4().hex[:6]}")
    orgs.add_member(db, organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER)
    project = projects_repo.create(db, organization_id=org.id, name="Bench", slug="bench", description=None)
    db.commit()
    registry = build_registry()
    worker = TaskWorker(registry, get_session_factory(), worker_id="bench-smoke", lease_seconds=600)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs = []
    for label in ("smoke-a", "smoke-b"):
        run, _ = service.create_run(
            db,
            registry,
            project=project,
            user=user,
            suite_key="core",
            suite_version="1.0.0",
            task_keys=None,
            provider_mode="scripted",
            label=label,
            max_tokens=None,
            time_limit_seconds=1800,
            idempotency_key=None,
        )
        for _ in range(50):
            check = get_session_factory()()
            status = check.get(WorkflowRun, run.boom_run_id).status
            check.close()
            if status in ("completed", "failed", "cancelled"):
                break
            worker.run_once()
        db.expire_all()
        run = db.get(BenchRun, run.id)
        runs.append(run)
        report = artifacts.read(db, artifacts.get_for_project(db, project.id, run.report_artifact_id)).data
        (out / f"bench-{label}.json").write_bytes(report)
        (out / f"bench-{label}.md").write_text(service.report_markdown(json.loads(report)), encoding="utf-8")
    a, b = runs
    comparison = service.compare(db, a, b)
    summary = {
        "runs": [
            {"id": r.id, "status": r.status, **(r.totals.get("summary") or {}), "digest": r.totals.get("result_digest")}
            for r in runs
        ],
        "compatible": comparison["compatible"],
        "reproducible": comparison.get("reproducible"),
        "regressions": len(comparison.get("regressions", [])),
        "note": "Scripted mode: AI-generated artifacts are replayed reference responses; "
        "not a measure of model quality.",
    }
    (out / "bench-smoke-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    ok = (
        all(
            r.status == "completed"
            and r.totals["summary"]["errors"] == 0
            and r.totals["summary"]["integrity_failed"] == 0
            for r in runs
        )
        and comparison["compatible"]
        and comparison["reproducible"]
        and not comparison["regressions"]
    )
    db.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
