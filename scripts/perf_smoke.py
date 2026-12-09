"""
BuildSphere performance and concurrency smoke (Phase 12). Measures; asserts nothing about speed.

Runs the real API in process (ASGI, one client per thread) and real Boom workers against a DISPOSABLE database
(DATABASE_URL must point at a throwaway database; the schema is dropped and recreated). Workloads:

  read        concurrent authenticated reads (project, runs, artifacts, usage)
  read+rl     the same with database rate limiting enabled (limiter overhead)
  write       concurrent idea upserts and run listings
  workflow    repository imports executed end to end by N worker threads (queue latency, duration, throughput)
  budget      concurrent LLM reservations against one tight budget (never exceeds the limit)

Reports p50/p95/p99 latency (p99 only with >= 200 samples), throughput, error rate and the environment.
    python scripts/perf_smoke.py --out perf.json [--scale 1]
"""

import argparse
import io
import json
import os
import platform
import statistics
import sys
import threading
import time
import uuid
import zipfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pct(values: list[float], p: float) -> float | None:
    if not values or (p >= 99 and len(values) < 200):
        return None
    ordered = sorted(values)
    k = min(len(ordered) - 1, max(0, round(p / 100 * (len(ordered) - 1))))
    return round(ordered[k] * 1000, 2)


def summarize(name: str, latencies: list[float], errors: int, wall: float, extra: dict | None = None) -> dict:
    n = len(latencies) + errors
    return {
        "workload": name,
        "requests": n,
        "errors": errors,
        "error_rate": round(errors / n, 4) if n else None,
        "p50_ms": pct(latencies, 50),
        "p95_ms": pct(latencies, 95),
        "p99_ms": pct(latencies, 99),
        "mean_ms": round(statistics.fmean(latencies) * 1000, 2) if latencies else None,
        "throughput_rps": round(n / wall, 1) if wall else None,
        "wall_seconds": round(wall, 2),
        **(extra or {}),
    }


def run_http(
    app, headers: dict, paths: Sequence[tuple[str, str, dict | None]], *, threads: int, per_thread: int
) -> tuple[list[float], int, float]:
    from fastapi.testclient import TestClient

    latencies: list[float] = []
    errors = 0
    conflicts = 0
    lock = threading.Lock()

    def worker(seed: int) -> None:
        nonlocal errors, conflicts
        for i in range(per_thread):
            method, path, body = paths[(seed + i) % len(paths)]
            t0 = time.perf_counter()
            r = client.request(method, path, headers=headers, json=body)
            dt = time.perf_counter() - t0
            with lock:
                if r.status_code == 409:
                    conflicts += 1  # optimistic-concurrency conflicts are correct behaviour, reported apart
                    latencies.append(dt)
                elif r.status_code >= 400:
                    errors += 1
                else:
                    latencies.append(dt)

    start = time.perf_counter()
    # One lifespan/event loop per app, as in a real ASGI worker. Per-thread TestClients each start a separate
    # loop against the same app and race FastAPI's lazy included-router caches on cold requests (#15974).
    # The shared portal still schedules concurrent requests; the caller threads and error criteria are unchanged.
    with TestClient(app) as client, ThreadPoolExecutor(threads) as pool:
        list(pool.map(worker, range(threads)))
    run_http.conflicts = conflicts  # type: ignore[attr-defined]
    return latencies, errors, time.perf_counter() - start


def make_zip(files: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("svc-main/app/__init__.py", "")
        for i in range(files):
            z.writestr(f"svc-main/app/mod_{i}.py", f"import os\n\n\ndef f_{i}(x):\n    return x + {i}\n")
        z.writestr("svc-main/requirements.txt", "fastapi==0.110.0\n")
    return buf.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="perf-results.json")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--repository-files", type=int, default=40)
    args = parser.parse_args()
    if "DATABASE_URL" not in os.environ:
        print("Set DATABASE_URL to a DISPOSABLE database.")
        return 2
    os.environ.setdefault("API_KEY", "perf-api-key")
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("LLM_PROVIDER", "fake")
    os.environ.setdefault("LLM_BUDGET_POLICY", "unrestricted")
    os.environ["RATE_LIMIT_BACKEND"] = "disabled"
    from src import config as config_module

    config_module.get_settings.cache_clear()
    if not 1 <= args.repository_files <= config_module.get_settings().pi_max_files - 2:
        parser.error("Repository file count must fit the configured import limit, including two support files.")
    import api as api_module
    import src.agents.models  # noqa: F401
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
    from src.boom.engine.worker import TaskWorker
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
    u = users_repo.create(db, email="perf@example.com", name="Perf")
    org = orgs.create(db, name="Perf", slug=f"perf-{uuid.uuid4().hex[:6]}")
    orgs.add_member(db, organization_id=org.id, user_id=u.id, role=MembershipRole.OWNER)
    project = projects_repo.create(db, organization_id=org.id, name="Perf", slug="perf", description=None)
    db.commit()
    app = api_module.app
    headers = {"X-API-Key": os.environ["API_KEY"], "X-User-Id": u.id}
    p = f"/v1/projects/{project.id}"
    reads = [
        ("GET", f"/platform/projects/{project.id}", None),
        ("GET", f"{p}/runs", None),
        ("GET", f"{p}/artifacts", None),
        ("GET", f"{p}/usage", None),
        ("GET", "/platform/organizations", None),
    ]
    scale = max(0.1, args.scale)
    per = int(50 * scale)
    results = []

    lat, err, wall = run_http(app, headers, reads, threads=8, per_thread=per)
    results.append(summarize("read (8 threads)", lat, err, wall))
    os.environ["RATE_LIMIT_BACKEND"] = "database"
    os.environ["RATE_LIMIT_USER_PER_MINUTE"] = "1000000"
    os.environ["RATE_LIMIT_ORG_PER_MINUTE"] = "1000000"
    os.environ["RATE_LIMIT_IP_PER_MINUTE"] = "1000000"
    config_module.get_settings.cache_clear()
    lat, err, wall = run_http(app, headers, reads, threads=8, per_thread=per)
    results.append(summarize("read with database rate limiting (8 threads)", lat, err, wall))
    os.environ["RATE_LIMIT_BACKEND"] = "disabled"
    config_module.get_settings.cache_clear()
    idea = {"title": "Perf idea", "description": "A booking service used to measure the API under load."}
    writes = [("PUT", f"{p}/intelligence/idea", idea), ("GET", f"{p}/intelligence", None)]
    lat, err, wall = run_http(app, headers, writes, threads=4, per_thread=max(5, per // 2))
    results.append(
        summarize(
            "write: idea upsert + overview (4 threads)",
            lat,
            err,
            wall,
            {"version_conflicts_409": run_http.conflicts},  # type: ignore[attr-defined]
        )
    )

    # Workflow: repository imports end to end through Boom with real worker threads.
    registry = build_registry()
    app.state.boom_registry = registry
    imports = max(4, int(12 * scale))
    from fastapi.testclient import TestClient

    archive = make_zip(args.repository_files)
    created = {}
    with TestClient(app) as client:
        for _ in range(imports):
            r = client.post(
                f"{p}/repository/imports/archive",
                content=archive,
                headers={**headers, "Content-Type": "application/zip"},
            )
            if r.status_code == 202:
                created[r.json()["id"]] = time.perf_counter()
    stop = threading.Event()
    workers = [TaskWorker(registry, get_session_factory(), lease_seconds=30) for _ in range(4)]
    threads = [threading.Thread(target=w.run_forever, kwargs={"poll_interval": 0.05, "stop": stop}) for w in workers]
    start = time.perf_counter()
    for t in threads:
        t.start()
    from src.boom.engine.models import WorkflowRun

    deadline = start + 300
    durations: dict[str, float] = {}
    while time.perf_counter() < deadline and len(durations) < len(created):
        check = get_session_factory()()
        for run in check.query(WorkflowRun).filter(WorkflowRun.id.in_(list(created))).all():
            if run.status in ("completed", "failed", "cancelled") and run.id not in durations:
                durations[run.id] = time.perf_counter() - start
        check.close()
        time.sleep(0.1)
    stop.set()
    for t in threads:
        t.join(30)
    check = get_session_factory()()
    statuses = [r.status for r in check.query(WorkflowRun).filter(WorkflowRun.id.in_(list(created))).all()]
    started = [
        r.started_at for r in check.query(WorkflowRun).filter(WorkflowRun.id.in_(list(created))).all() if r.started_at
    ]
    check.close()
    wall = time.perf_counter() - start
    failed = sum(1 for s in statuses if s != "completed")
    results.append(
        summarize(
            f"workflow: {len(created)} repository imports, 4 workers",
            list(durations.values()),
            failed + (len(created) - len(durations)),
            wall,
            {
                "runs_completed": statuses.count("completed"),
                "runs_started": len(started),
                "synthetic_python_files": args.repository_files,
                "archive_bytes": len(archive),
                "cache_behavior": "Repeated identical imports exercise snapshot and analysis reuse.",
                "note": "latency = time from worker start until each run finished",
            },
        )
    )

    # Budget: concurrent reservations against one budget must never exceed it.
    os.environ["LLM_BUDGET_POLICY"] = "enforce"
    config_module.get_settings.cache_clear()
    from src.llm.metering import UsageEstimate
    from src.platform.usage import service as usage
    from src.platform.usage.models import UsageLedgerEntry

    usage.upsert_budget(
        db,
        organization_id=org.id,
        scope_type="organization",
        scope_id=org.id,
        period="total",
        limit_requests=50,
        limit_tokens=None,
        limit_cost_micros=None,
        enabled=True,
        actor_id=u.id,
    )
    granted, denied, budget_lat = [], [], []

    def reserve(_: int) -> None:
        meter = usage.LedgerMeter(
            get_session_factory(), usage.UsageScope(organization_id=org.id, project_id=project.id, user_id=u.id)
        )
        t0 = time.perf_counter()
        try:
            granted.append(meter.reserve(UsageEstimate(provider="fake", model="m", input_tokens=10, output_tokens=10)))
        except Exception:  # noqa: BLE001
            denied.append(1)
        budget_lat.append(time.perf_counter() - t0)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(reserve, range(80)))
    wall = time.perf_counter() - t0
    total = db.query(UsageLedgerEntry).filter(UsageLedgerEntry.organization_id == org.id).count()
    results.append(
        summarize(
            "budget: 80 concurrent reservations, limit 50",
            budget_lat,
            0,
            wall,
            {"granted": len(granted), "denied": len(denied), "ledger_rows": total, "limit_held": total <= 50},
        )
    )
    db.close()
    env = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpus": os.cpu_count(),
        "database": engine.dialect.name,
        "in_process_asgi": True,
        "note": "In-process ASGI client (no network hop); results describe this machine only, not production capacity.",
    }
    doc = {"environment": env, "results": results}
    Path(args.out).write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(json.dumps(doc, indent=2))
    ok = all(r["errors"] == 0 for r in results if not r["workload"].startswith("budget")) and results[-1]["limit_held"]
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
