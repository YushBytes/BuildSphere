"""
BuildSphere Bench API (Phase 12). Suites are built-in, versioned datasets readable by any authenticated user; runs,
results, reports and comparisons are project-scoped and private to the organization.

- GET  /v1/bench/suites                                         suites (all versions)
- GET  /v1/bench/suites/{key}/{version}                         suite details, dataset provenance, scoring
- GET  /v1/bench/suites/{key}/{version}/tasks                   tasks with inputs, expectations and hashes
- GET  /v1/projects/{project_id}/bench/overview                 counts, latest run, latest summary
- POST /v1/projects/{project_id}/bench/runs                     owner/admin; 202; Idempotency-Key supported
- GET  /v1/projects/{project_id}/bench/runs                     history
- GET  /v1/projects/{project_id}/bench/runs/{id}                status, progress, budget, totals
- POST /v1/projects/{project_id}/bench/runs/{id}/cancel         the member who started it, or an owner/admin
- GET  /v1/projects/{project_id}/bench/runs/{id}/results        per-task results with evidence
- GET  /v1/projects/{project_id}/bench/runs/{id}/report         ?format=json|markdown (the stored, hashed artifact)
- GET  /v1/projects/{project_id}/bench/compare                  ?baseline=&candidate= (compatibility checked)
- GET  /v1/projects/{project_id}/bench/regressions              latest completed run vs the previous compatible one
"""

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine.api import get_registry
from src.boom.engine.registry import Registry
from src.platform.api.deps import get_admin_project, get_authorized_project, get_current_user, get_db
from src.platform.models import Project, User
from src.platform.services import authorization

from . import service
from .models import BenchResult, BenchRun, BenchSuite

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["bench"])


def _error(exc: service.BenchError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code.lower(), "detail": exc.message})


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite_key: str = Field(min_length=1, max_length=60)
    suite_version: str = Field(min_length=1, max_length=20)
    task_keys: list[str] | None = Field(default=None, max_length=service.MAX_TASKS_PER_RUN)
    provider_mode: Literal["scripted", "configured"] = "scripted"
    label: str | None = Field(default=None, max_length=120)
    max_tokens: int | None = Field(default=None, gt=0, le=50_000_000)
    time_limit_seconds: int = Field(default=1800, ge=30, le=4 * 3600)


def _suite_view(s: BenchSuite) -> dict:
    return {
        "key": s.key,
        "version": s.version,
        "name": s.name,
        "description": s.description,
        "category": s.category,
        "status": s.status,
        "dataset_version": s.dataset_version,
        "dataset_ref": s.dataset_ref,
        "dataset_sha256": s.dataset_sha256,
        "evaluator_version": s.evaluator_version,
        "scoring": s.scoring,
        "scoring_sha256": s.scoring_sha256,
        "task_count": s.task_count,
    }


@router.get("/v1/bench/suites")
def list_suites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        service.ensure_seeded(db)
    except service.BenchError as exc:
        return _error(exc)
    rows = db.execute(select(BenchSuite).order_by(BenchSuite.key, BenchSuite.version)).scalars()
    return {"items": [_suite_view(s) for s in rows]}


@router.get("/v1/bench/suites/{key}/{version}")
def get_suite(key: str, version: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        suite = service.suite_or_404(db, key, version)
    except service.BenchError as exc:
        return _error(exc)
    tasks = service.tasks_of(db, suite)
    cats: dict[str, int] = {}
    for t in tasks:
        cats[t.category] = cats.get(t.category, 0) + 1
    return {**_suite_view(suite), "categories": cats}


@router.get("/v1/bench/suites/{key}/{version}/tasks")
def get_tasks(key: str, version: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        suite = service.suite_or_404(db, key, version)
    except service.BenchError as exc:
        return _error(exc)
    return {
        "items": [
            {
                "key": t.key,
                "category": t.category,
                "difficulty": t.difficulty,
                "kind": t.kind,
                "evaluation_method": t.evaluation_method,
                "control": t.control,
                "scripted_only": t.scripted_only,
                "content_sha256": t.content_sha256,
                "dataset_version": t.dataset_version,
                "expected": t.content.get("expected"),
                "constraints": t.content.get("constraints"),
            }
            for t in service.tasks_of(db, suite)
        ]
    }


def _run(db: Session, project: Project, run_id: str) -> BenchRun:
    r = db.get(BenchRun, run_id)
    if r is None or r.project_id != project.id or r.organization_id != project.organization_id:
        raise service.BenchError("RUN_NOT_FOUND", "Bench run not found.", 404)
    return r


@router.get("/v1/projects/{project_id}/bench/overview")
def overview(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    try:
        service.ensure_seeded(db)
    except service.BenchError as exc:
        return _error(exc)
    runs = list(
        db.execute(
            select(BenchRun).where(BenchRun.project_id == project.id).order_by(BenchRun.created_at.desc())
        ).scalars()
    )
    latest = runs[0] if runs else None
    latest_done = next((r for r in runs if r.status == "completed"), None)
    return {
        "suites": db.query(BenchSuite).count(),
        "runs": len(runs),
        "runs_by_status": {
            s: sum(r.status == s for r in runs) for s in ("queued", "running", "completed", "failed", "cancelled")
        },
        "latest_run": service.run_view(db, latest) if latest else None,
        "latest_completed": service.run_view(db, latest_done) if latest_done else None,
    }


@router.post("/v1/projects/{project_id}/bench/runs", status_code=202)
def create_run(
    body: RunCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=80),
):
    try:
        run, created = service.create_run(
            db,
            registry,
            project=project,
            user=user,
            suite_key=body.suite_key,
            suite_version=body.suite_version,
            task_keys=body.task_keys,
            provider_mode=body.provider_mode,
            label=body.label,
            max_tokens=body.max_tokens,
            time_limit_seconds=body.time_limit_seconds,
            idempotency_key=idempotency_key,
        )
    except service.BenchError as exc:
        db.rollback()
        return _error(exc)
    return JSONResponse(status_code=202 if created else 200, content=service.run_view(db, run))


@router.get("/v1/projects/{project_id}/bench/runs")
def list_runs(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
):
    rows = db.execute(
        select(BenchRun).where(BenchRun.project_id == project.id).order_by(BenchRun.created_at.desc()).limit(limit)
    ).scalars()
    return {"items": [service.run_view(db, r) for r in rows]}


@router.get("/v1/projects/{project_id}/bench/runs/{run_id}")
def get_run(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    try:
        return service.run_view(db, _run(db, project, run_id))
    except service.BenchError as exc:
        return _error(exc)


@router.post("/v1/projects/{project_id}/bench/runs/{run_id}/cancel")
def cancel_run(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    from datetime import UTC, datetime

    from src.boom.engine import service as engine

    try:
        r = _run(db, project, run_id)
    except service.BenchError as exc:
        return _error(exc)
    authorization.require_initiator_or_admin(db, project=project, user=user, created_by=r.created_by, action="cancel")
    if r.status in ("completed", "failed", "cancelled"):
        return JSONResponse(
            status_code=409, content={"code": "already_finished", "detail": f"The run is already {r.status}."}
        )
    if r.boom_run_id:
        try:
            engine.cancel_run(db, registry, r.boom_run_id, actor=f"user:{user.id}")
        except engine.InvalidRunState:
            db.rollback()
    db.expire_all()
    r = _run(db, project, run_id)
    if r.status not in ("completed", "failed", "cancelled"):
        r.status, r.failure_code, r.completed_at = "cancelled", "CANCELLED", datetime.now(UTC)
    from src.platform.services import audit

    audit.record(
        db,
        action="bench.run.cancelled",
        resource_type="bench_run",
        resource_id=r.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
    )
    db.commit()
    return service.run_view(db, r)


@router.get("/v1/projects/{project_id}/bench/runs/{run_id}/results")
def results(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    status: str | None = Query(None, max_length=20),
    category: str | None = Query(None, max_length=60),
):
    try:
        r = _run(db, project, run_id)
    except service.BenchError as exc:
        return _error(exc)
    q = select(BenchResult).where(BenchResult.run_id == r.id)
    if status:
        q = q.where(BenchResult.status == status)
    if category:
        q = q.where(BenchResult.category == category)
    rows = db.execute(q.order_by(BenchResult.task_key)).scalars()
    return {
        "items": [
            {
                "task": x.task_key,
                "category": x.category,
                "status": x.status,
                "score": x.score,
                "metrics": x.metrics,
                "evidence": x.evidence,
                "failed_assertions": x.failed_assertions,
                "failure_category": x.failure_category,
                "task_content_sha256": x.task_content_sha256,
                "duration_ms": x.duration_ms,
                "tokens": x.tokens,
                "provider_attempts": x.provider_attempts,
                "cost_micros": x.cost_micros,
                "provider": x.provider,
                "created_at": x.created_at.isoformat(),
            }
            for x in rows
        ]
    }


@router.get("/v1/projects/{project_id}/bench/runs/{run_id}/report")
def report(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    format: Literal["json", "markdown"] = Query("json"),
):
    from src.platform.artifacts import service as artifacts

    try:
        r = _run(db, project, run_id)
    except service.BenchError as exc:
        return _error(exc)
    if not r.report_artifact_id:
        return JSONResponse(
            status_code=409, content={"code": "report_not_ready", "detail": "The report is not available yet."}
        )
    if format == "json":
        row = artifacts.get_for_project(db, project.id, r.report_artifact_id)
    else:
        from src.platform.artifacts.models import Artifact

        row = (
            db.execute(
                select(Artifact).where(
                    Artifact.project_id == project.id,
                    Artifact.artifact_type == "bench_report_markdown",
                    Artifact.run_id == r.boom_run_id,
                )
            )
            .scalars()
            .first()
        )
    if row is None:
        return JSONResponse(status_code=404, content={"code": "report_not_found", "detail": "Report artifact missing."})
    try:
        content = artifacts.read(db, row)
    except artifacts.ArtifactIntegrityError:
        return JSONResponse(
            status_code=409,
            content={"code": "artifact_integrity_failed", "detail": "The stored report no longer matches its hash."},
        )
    return Response(
        content.data,
        media_type="application/json" if format == "json" else "text/markdown",
        headers={
            "X-Artifact-Sha256": row.sha256,
            "Content-Disposition": f'attachment; filename="bench-{r.id[:8]}.{"json" if format == "json" else "md"}"',
        },
    )


@router.get("/v1/projects/{project_id}/bench/compare")
def compare(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    baseline: str = Query(..., max_length=36),
    candidate: str = Query(..., max_length=36),
):
    try:
        return service.compare(db, _run(db, project, baseline), _run(db, project, candidate))
    except service.BenchError as exc:
        return _error(exc)


@router.get("/v1/projects/{project_id}/bench/regressions")
def regressions(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    done = list(
        db.execute(
            select(BenchRun)
            .where(BenchRun.project_id == project.id, BenchRun.status == "completed")
            .order_by(BenchRun.completed_at.desc())
        ).scalars()
    )
    if not done:
        return {"latest": None, "baseline": None, "comparison": None, "note": "No completed runs yet."}
    latest = done[0]
    previous = next(
        (
            r
            for r in done[1:]
            if (
                r.suite_key,
                r.suite_version,
                r.dataset_sha256,
                r.evaluator_version,
                r.scoring_sha256,
                r.task_set_sha256,
            )
            == (
                latest.suite_key,
                latest.suite_version,
                latest.dataset_sha256,
                latest.evaluator_version,
                latest.scoring_sha256,
                latest.task_set_sha256,
            )
        ),
        None,
    )
    if previous is None:
        return {
            "latest": service.run_view(db, latest),
            "baseline": None,
            "comparison": None,
            "note": "No earlier compatible run (same suite version, dataset, evaluator, scoring and task set).",
        }
    return {
        "latest": service.run_view(db, latest),
        "baseline": service.run_view(db, previous),
        "comparison": service.compare(db, previous, latest),
    }
