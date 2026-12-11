"""Representative bounded reads. All rows are disposable synthetic performance fixtures."""

import json
import os
import platform
import sqlite3
import time
from pathlib import Path

import pytest
from sqlalchemy import event

from src.platform.models import Project
from src.project_intel.models import ProjectAnalysis, RepositorySnapshot, SnapshotFile
from src.project_intel.portfolio import portfolio_page


@pytest.mark.parametrize("size", [0, 12, 120, 1000])
def test_bounded_portfolio_workloads(db, organization, user, size):
    org_id = organization.id
    _ = user.id
    for i in range(size):
        project = Project(organization_id=org_id, name=f"Synthetic project {i:04}", slug=f"synthetic-{i}")
        db.add(project)
        db.flush()
        if i % 3 == 0:
            snapshot = RepositorySnapshot(
                organization_id=org_id,
                project_id=project.id,
                source_type="archive",
                manifest_sha256=f"{i:064x}",
                file_count=1,
                total_bytes=20,
                languages={"Python": 1},
                skipped={},
                status="ready",
            )
            db.add(snapshot)
            db.flush()
            db.add(
                SnapshotFile(
                    snapshot_id=snapshot.id,
                    path="app/main.py",
                    sha256="a" * 64,
                    size_bytes=20,
                    language="Python",
                    category="source",
                    content_status="stored",
                )
            )
            db.add(
                ProjectAnalysis(
                    snapshot_id=snapshot.id,
                    project_id=project.id,
                    organization_id=org_id,
                    analyzer_version="synthetic-performance",
                    status="ready",
                )
            )
    db.commit()
    _ = user.id
    counts = []
    timings = []
    engine = db.get_bind()
    queries = []

    def observe(*args):
        queries.append(args[2])

    event.listen(engine, "before_cursor_execute", observe)
    try:
        for _ in range(3):
            queries.clear()
            started = time.perf_counter()
            result = portfolio_page(db, organization_id=org_id, user=user, limit=12)
            timings.append(round((time.perf_counter() - started) * 1000, 3))
            counts.append(len(queries))
            assert result["total"] == size and len(result["items"]) <= 12
            assert all(len(entry["preview"]) <= 12 for entry in result["items"])
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    assert max(counts) <= 10
    if os.getenv("BUILDSPHERE_CAPTURE_WORKSPACE_PERF") == "1":
        path = Path("outputs/phase04/performance.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (
            {
                "scope": "Synthetic disposable performance fixtures; no real product projects or analysis claims",
                "platform": platform.platform(),
                "database": engine.dialect.name,
                "sqlite_version": sqlite3.sqlite_version,
                "measurements": [],
            }
            if size == 0
            else json.loads(path.read_text())
        )
        data["measurements"].append(
            {
                "projects": size,
                "page_limit": 12,
                "service_query_counts": counts,
                "service_ms": timings,
                "response_bytes": len(json.dumps(result, default=str).encode()),
            }
        )
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
