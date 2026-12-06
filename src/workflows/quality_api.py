"""
Quality Guardian API (Phase 7). Base: /v1/projects/{project_id}/quality

Every route needs the service API key and a platform user (ADR-012: the
`dev_header` identity is an unverified development stub, not production
authentication). Project membership is checked on every route; ids from
other projects return 404. Plan approval, finding suppression / accepted
risk, gate re-evaluation and policy changes need an owner/admin and are
audited. Handlers validate, record and read; verification runs in Boom
(`quality_verification@1`) and project code runs only in the Assembly Sandbox.
"""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import TaskSummary, get_registry
from src.boom.engine.models import Task
from src.config import get_settings
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.database import get_session_factory
from src.platform.models import Project, User
from src.platform.services import audit, authorization
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError
from src.quality import architecture_policy, gates, history, profiles, vulns
from src.quality.contracts import GUARDIAN_VERSION, QualityRunRequest
from src.quality.harness import HARNESSES
from src.quality.models import (
    TERMINAL_RUN_STATES,
    QualityCheck,
    QualityEvidence,
    QualityFinding,
    QualityFindingState,
    QualityGateDecision,
    QualityPolicy,
    QualityReport,
    QualityRun,
)
from src.quality.source import InputError

from . import quality as qg

router = APIRouter(
    prefix="/v1/projects/{project_id}/quality", dependencies=[Depends(require_api_key)], tags=["quality-guardian"]
)


def _error(http_status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=http_status, content={"code": code, "detail": detail, **extra})


def _run(db: Session, project: Project, run_id: str) -> QualityRun:
    q = db.get(QualityRun, run_id)
    if q is None or q.project_id != project.id or q.organization_id != project.organization_id:
        raise NotFoundError(f"Quality run {run_id} not found.")
    return q


def _run_view(db: Session, q: QualityRun, *, tasks: bool = True) -> dict[str, Any]:
    counts: dict[str, int] = {
        str(k): int(v)
        for k, v in db.execute(
            select(QualityCheck.status, func.count())
            .where(QualityCheck.quality_run_id == q.id)
            .group_by(QualityCheck.status)
        ).all()
    }
    view: dict[str, Any] = {
        "id": q.id,
        "run_id": q.run_id,
        "status": q.status,
        "profile": {"id": q.profile_id, "version": q.profile_version},
        "guardian_version": q.guardian_version,
        "input": q.input_identity,
        "revision_sha256": q.revision_sha256,
        "baseline_run_id": q.baseline_run_id,
        "plan_sha256": q.plan_sha256,
        "requires_approval": q.requires_approval,
        "approval_reasons": q.approval_reasons,
        "approved": (q.approved_plan_sha256 == q.plan_sha256) if q.requires_approval else None,
        "approved_by": q.approved_by,
        "approval_source": q.approval_source,
        "gate_outcome": q.gate_outcome,
        "check_status_counts": counts,
        "environment": q.environment,
        "resources": q.resources,
        "failure_code": q.failure_code,
        "failure_message": q.failure_message,
        "created_by": q.created_by,
        "created_at": q.created_at.isoformat(),
        "started_at": q.started_at.isoformat() if q.started_at else None,
        "completed_at": q.completed_at.isoformat() if q.completed_at else None,
    }
    if tasks:
        view["tasks"] = [
            TaskSummary.model_validate(t).model_dump(mode="json")
            for t in db.query(Task).filter(Task.run_id == q.run_id).order_by(Task.created_at, Task.key)
        ]
    return view


# ── profiles and capabilities ────────────────────────────────────────────────


@router.get("/profiles")
def list_profiles(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    override = qg.latest_policy(db, project.id, "profile_override")
    return {
        "items": [p.view() for p in profiles.PROFILES.values()],
        "project_override": {"version": override.version, "document": override.document} if override else None,
    }


@router.get("/capabilities")
def capabilities(project: Project = Depends(get_authorized_project)):
    s = get_settings()
    try:
        bundle = vulns.load_bundle()
        feed: dict[str, Any] = {"available": True, **bundle.identity()}
    except vulns.FeedUnavailable as exc:
        feed = {"available": False, "reason": str(exc)}
    return {
        "guardian_version": GUARDIAN_VERSION,
        "sandbox_available": qg.sandbox_available(),
        "runtime_profile": "fake" if s.sandbox_backend == "fake" else s.sandbox_isolation,
        "images": {
            "base": s.quality_base_image if s.quality_base_image in s.sandbox_images else None,
            "tools": s.quality_tool_image if s.quality_tool_image in s.sandbox_images else None,
        },
        "advisory_database": feed,
        "harnesses": [{"label": h.label, "tool": h.tool, "sha256": h.sha256} for h in HARNESSES.values()],
        "checks": {
            c.check_id: {"title": c.title, "executes_code": c.executes_code, "description": c.description}
            for c in profiles.CHECKS.values()
        },
        "support": {
            "python": {
                "build": "byte-compilation (sandbox)",
                "tests": "pytest (tool image) or unittest",
                "lint": "ruff (tool image)",
                "format": "ruff format --check (tool image)",
                "typecheck": "mypy (tool image)",
                "migrations_runtime": "Alembic on disposable SQLite",
            },
            "javascript/typescript": {
                "build/tests/lint/typecheck": "not supported (no curated toolchain image; "
                "no dependency installation without network)",
                "sast": "pattern rules",
                "dependencies": "package-lock.json",
            },
            "java/go/rust/.NET": {
                "build/tests/lint/typecheck": "not supported",
                "dependencies": "go.mod, Cargo.lock, pom.xml/csproj with exact versions",
            },
            "test_report_formats": ["JUnit XML", "BuildSphere unittest harness JSON"],
            "migration_graphs": ["Alembic", "Django (graph only)", "Flyway (version numbering)"],
            "openapi": "JSON documents (YAML listed, not validated)",
            "accessibility": "static HTML parsing; JSX/TSX/Vue pattern heuristics; no browser",
            "performance": "durations/resources of this run and static asset sizes; no benchmarks",
        },
    }


# ── runs ─────────────────────────────────────────────────────────────────────


@router.post("/runs", status_code=202)
def start_run(
    payload: QualityRunRequest,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=255),
):
    try:
        q, created = qg.create_quality_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            req=payload,
            actor_id=user.id,
            idempotency_key=idempotency_key,
        )
    except profiles.UnknownProfile as exc:
        return _error(422, "unknown_profile", str(exc))
    except InputError as exc:
        db.rollback()
        return _error(exc.status, exc.code.lower(), exc.message)
    except engine.RunConflict as exc:
        db.rollback()
        return _error(409, "idempotency_conflict", str(exc))
    audit.record(
        db,
        action="quality.run.started",
        resource_type="quality_run",
        resource_id=q.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={
            "profile": f"{q.profile_id}@{q.profile_version}",
            "revision_sha256": q.revision_sha256,
            "input": q.input_kind,
        },
    )
    db.commit()
    response.status_code = 202 if created else 200
    return _run_view(db, q)


@router.get("/runs")
def list_runs(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    status: str | None = Query(None, max_length=20),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(QualityRun).where(QualityRun.project_id == project.id)
    if status:
        base = base.where(QualityRun.status == status)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(QualityRun.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_run_view(db, q, tasks=False) for q in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}")
def get_run(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _run_view(db, _run(db, project, run_id))


@router.get("/runs/{run_id}/plan")
def get_plan(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    q = _run(db, project, run_id)
    if not q.plan_sha256:
        return _error(409, "plan_not_ready", "The verification plan has not been created yet.")
    return qg.plan_view(q)


class PlanDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    plan_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(default=None, max_length=2000)


@router.post("/runs/{run_id}/approval")
def decide_plan(
    run_id: str,
    payload: PlanDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    q = _run(db, project, run_id)
    gate = db.execute(select(Task).where(Task.run_id == q.run_id, Task.key == "approval")).scalar_one()
    if gate.status != "waiting_approval":
        return _error(409, "not_waiting_for_approval", "This quality run is not waiting for plan approval.")
    from src.quality.planning import plan_hash

    if payload.plan_sha256 != q.plan_sha256 or plan_hash(q.plan) != q.plan_sha256:
        return _error(409, "plan_mismatch", "The hash does not match the exact plan awaiting approval.")
    now = datetime.now(UTC)
    engine.lock_run(db, q.run_id, now)
    if payload.decision == "approved":
        q.approved_plan_sha256, q.approved_by, q.approved_at, q.status = q.plan_sha256, user.id, now, "running"
    else:
        decision = gates.evaluate(q.resolved_profile, [], [], blocked_reason="PLAN_REJECTED")
        qg.record_gate(db, q, decision, trigger="rejected", actor=user.id)
        q.status, q.failure_code = "failed", "PLAN_REJECTED"
        q.failure_message, q.completed_at = payload.note or "The verification plan was rejected.", now
    engine.emit(
        db,
        q.run_id,
        "QUALITY_APPROVAL_DECIDED",
        actor=f"user:{user.id}",
        payload={"quality_run_id": q.id, "decision": payload.decision, "plan_sha256": q.plan_sha256},
    )
    audit.record(
        db,
        action=f"quality.plan.{payload.decision}",
        resource_type="quality_run",
        resource_id=q.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"plan_sha256": q.plan_sha256, "executions": len((q.plan or {}).get("executions", []))},
    )
    db.commit()
    engine.resolve_gate(
        db, registry, q.run_id, "approval", approved=payload.decision == "approved", actor=f"user:{user.id}"
    )
    db.expire_all()
    return _run_view(db, _run(db, project, run_id))


@router.post("/runs/{run_id}/cancel")
def cancel_run(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    q = _run(db, project, run_id)
    authorization.require_initiator_or_admin(db, project=project, user=user, created_by=q.created_by, action="cancel")
    if q.status in TERMINAL_RUN_STATES:
        return _error(409, "already_finished", f"The quality run is already {q.status}.")
    try:
        engine.cancel_run(db, registry, q.run_id, actor=f"user:{user.id}")
    except engine.InvalidRunState:
        db.rollback()
    db.expire_all()
    q = _run(db, project, run_id)
    if q.status not in TERMINAL_RUN_STATES:
        q.status, q.failure_code, q.completed_at = "cancelled", "CANCELLED", datetime.now(UTC)
        db.commit()
    qg.sync_finished_run(get_session_factory(), registry, q.run_id)  # stops its sandbox jobs
    audit.record(
        db,
        action="quality.run.cancelled",
        resource_type="quality_run",
        resource_id=q.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={},
    )
    db.commit()
    db.expire_all()
    return _run_view(db, _run(db, project, run_id))


# ── results ──────────────────────────────────────────────────────────────────


@router.get("/runs/{run_id}/checks")
def list_checks(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    q = _run(db, project, run_id)
    rows = db.execute(select(QualityCheck).where(QualityCheck.quality_run_id == q.id).order_by(QualityCheck.check_id))
    return {"items": [qg.check_view(c) for c in rows.scalars()]}


def _check(db: Session, q: QualityRun, check_id: str) -> QualityCheck:
    c = db.execute(
        select(QualityCheck).where(QualityCheck.quality_run_id == q.id, QualityCheck.check_id == check_id)
    ).scalar_one_or_none()
    if c is None:
        raise NotFoundError(f"The {check_id} check is not part of this run's profile.")
    return c


@router.get("/runs/{run_id}/tests")
def get_tests(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    outcome: Literal["passed", "failed", "error", "skipped"] | None = None,
    limit: int = Query(500, ge=1, le=2000),
):
    c = _check(db, _run(db, project, run_id), "tests")
    cases = (c.details or {}).get("cases", [])
    if outcome:
        cases = [x for x in cases if x.get("outcome") == outcome]
    return {
        "status": c.status,
        "reason_code": c.reason_code,
        "summary": c.summary,
        "metrics": c.metrics,
        "tool": c.tool,
        "flaky_signals": (c.details or {}).get("flaky_signals", []),
        "cases": cases[:limit],
        "total_cases": len(cases),
        "sandbox_job_id": c.sandbox_job_id,
    }


@router.get("/runs/{run_id}/findings")
def list_findings(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    check_id: str | None = Query(None, max_length=40),
    category: str | None = Query(None, max_length=20),
    severity: str | None = Query(None, max_length=10),
    state: str | None = Query(None, max_length=20),
    kind: str | None = Query(None, max_length=20),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    q = _run(db, project, run_id)
    stmt = select(QualityFinding).where(QualityFinding.quality_run_id == q.id)
    for col, value in (
        (QualityFinding.check_id, check_id),
        (QualityFinding.category, category),
        (QualityFinding.severity, severity),
        (QualityFinding.state, state),
        (QualityFinding.kind, kind),
    ):
        if value:
            stmt = stmt.where(col == value)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(QualityFinding.check_id, QualityFinding.path, QualityFinding.line_start)
        .limit(limit)
        .offset(offset)
    ).scalars()
    return {"items": [qg.finding_view(f) for f in rows], "total": total, "limit": limit, "offset": offset}


def _check_with_findings(db: Session, q: QualityRun, check_id: str) -> dict[str, Any]:
    c = _check(db, q, check_id)
    findings = [
        qg.finding_view(f)
        for f in db.execute(
            select(QualityFinding).where(QualityFinding.quality_run_id == q.id, QualityFinding.check_id == check_id)
        ).scalars()
    ]
    return {"check": qg.check_view(c), "findings": findings}


@router.get("/runs/{run_id}/dependencies")
def get_dependencies(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _check_with_findings(db, _run(db, project, run_id), "dependency_vulnerabilities")


@router.get("/runs/{run_id}/secrets")
def get_secrets(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _check_with_findings(db, _run(db, project, run_id), "secrets")


@router.get("/runs/{run_id}/architecture")
def get_architecture(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _check_with_findings(db, _run(db, project, run_id), "architecture")


@router.get("/runs/{run_id}/evidence")
def list_evidence(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    q = _run(db, project, run_id)
    rows = db.execute(
        select(QualityEvidence).where(QualityEvidence.quality_run_id == q.id).order_by(QualityEvidence.created_at)
    ).scalars()
    return {
        "items": [
            {
                "id": e.id,
                "check_id": e.check_id,
                "kind": e.kind,
                "artifact_id": e.artifact_id,
                "sha256": e.sha256,
                "description": e.description,
                "metadata": e.metadata_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in rows
        ]
    }


def _gate_view(g: QualityGateDecision) -> dict[str, Any]:
    return {
        "id": g.id,
        "outcome": g.outcome,
        "policy_version": g.policy_version,
        "trigger": g.trigger,
        "decided_by": g.decided_by,
        "created_at": g.created_at.isoformat(),
        "decision": g.decision,
    }


@router.get("/runs/{run_id}/gate")
def get_gate(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    q = _run(db, project, run_id)
    rows = list(
        db.execute(
            select(QualityGateDecision)
            .where(QualityGateDecision.quality_run_id == q.id)
            .order_by(QualityGateDecision.created_at)
        ).scalars()
    )
    if not rows:
        return _error(409, "gate_not_decided", "No gate decision has been made for this run yet.", status=q.status)
    return {"current": _gate_view(rows[-1]), "history": [_gate_view(g) for g in rows]}


@router.post("/runs/{run_id}/gate/evaluate")
def reevaluate_gate(
    run_id: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-applies the same deterministic gate with current finding states (e.g. after a waiver)."""
    q = _run(db, project, run_id)
    if q.status != "completed":
        return _error(409, "run_not_completed", "Only completed runs can be re-evaluated.")
    engine.lock_run(db, q.run_id, datetime.now(UTC))
    decision = qg.evaluate_gate(db, q)
    gd = qg.record_gate(db, q, decision, trigger="re_evaluation", actor=user.id)
    doc = qg.build_report(db, q, gd)
    ids = qg.store_report(db, None, q, doc, gd)
    audit.record(
        db,
        action="quality.gate.reevaluated",
        resource_type="quality_run",
        resource_id=q.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"outcome": decision["outcome"], "decision_id": gd.id, **ids},
    )
    db.commit()
    return {"current": _gate_view(gd), "reports": ids}


@router.get("/runs/{run_id}/report")
def get_report(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    format: Literal["json", "markdown"] = "json",
):
    q = _run(db, project, run_id)
    rep = db.execute(
        select(QualityReport)
        .where(QualityReport.quality_run_id == q.id, QualityReport.format == format)
        .order_by(QualityReport.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    row = artifacts.get_for_project(db, project.id, rep.artifact_id) if rep else None
    if row is None:
        raise NotFoundError("The report is not available (yet).")
    try:
        data = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored report failed integrity verification.")
    headers = {"X-Content-Type-Options": "nosniff", "X-Report-Sha256": row.sha256, "X-Report-Artifact-Id": row.id}
    if format == "markdown":
        return PlainTextResponse(data.decode("utf-8"), media_type="text/markdown; charset=utf-8", headers=headers)
    return JSONResponse(json.loads(data), headers=headers)


@router.get("/compare")
def compare(
    base: str = Query(..., min_length=1, max_length=36),
    head: str = Query(..., min_length=1, max_length=36),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    b, h = _run(db, project, base), _run(db, project, head)
    if b.status != "completed" or h.status != "completed":
        return _error(409, "runs_not_completed", "Both runs must be completed to be compared.")

    def parts(q: QualityRun) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        checks = [
            qg.check_view(c)
            for c in db.execute(select(QualityCheck).where(QualityCheck.quality_run_id == q.id)).scalars()
        ]
        meta = {
            "id": q.id,
            "guardian_version": q.guardian_version,
            "profile_id": q.profile_id,
            "revision_sha256": q.revision_sha256,
            "gate_outcome": q.gate_outcome,
        }
        return meta, checks, qg.run_findings(db, q.id)

    bm, bc, bf = parts(b)
    hm, hc, hf = parts(h)
    return history.compare(bm, hm, bc, hc, bf, hf)


# ── finding lifecycle (suppression / accepted risk) ─────────────────────────


def _state(db: Session, project: Project, fingerprint: str) -> QualityFindingState:
    st = db.get(QualityFindingState, (project.id, fingerprint))
    if st is None:
        raise NotFoundError(f"Finding {fingerprint} has not been observed in this project.")
    return st


def _state_view(st: QualityFindingState) -> dict[str, Any]:
    return {
        "fingerprint": st.fingerprint,
        "check_id": st.check_id,
        "rule": st.rule,
        "first_seen_run_id": st.first_seen_run_id,
        "first_seen_at": st.first_seen_at.isoformat(),
        "last_seen_run_id": st.last_seen_run_id,
        "last_seen_at": st.last_seen_at.isoformat(),
        "suppression": st.suppression,
        "reason": st.reason,
        "decided_by": st.decided_by,
        "decided_at": st.decided_at.isoformat() if st.decided_at else None,
        "expires_at": st.expires_at.isoformat() if st.expires_at else None,
    }


@router.get("/findings/{fingerprint}")
def get_finding_state(
    fingerprint: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    st = _state(db, project, fingerprint)
    occurrences = db.execute(
        select(QualityFinding.quality_run_id, QualityFinding.severity, QualityFinding.state, QualityFinding.created_at)
        .where(QualityFinding.project_id == project.id, QualityFinding.fingerprint == fingerprint)
        .order_by(QualityFinding.created_at.desc())
        .limit(50)
    ).all()
    return {
        **_state_view(st),
        "occurrences": [
            {"quality_run_id": r[0], "severity": r[1], "state": r[2], "observed_at": r[3].isoformat()}
            for r in occurrences
        ],
    }


class SuppressionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["suppressed", "accepted_risk"]
    reason: str = Field(min_length=10, max_length=2000)
    expires_at: datetime | None = None


@router.put("/findings/{fingerprint}/suppression")
def suppress_finding(
    fingerprint: str,
    payload: SuppressionRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Owner/admin only, with a reason; audited. `suppressed` = false positive; `accepted_risk` = known and tolerated
    (never for critical findings, and only up to the profile's limit). Agents have no route or tool for this.
    """
    st = _state(db, project, fingerprint)
    latest = db.execute(
        select(QualityFinding)
        .where(QualityFinding.project_id == project.id, QualityFinding.fingerprint == fingerprint)
        .order_by(QualityFinding.created_at.desc())
        .limit(1)
    ).scalar_one()
    q = db.get(QualityRun, latest.quality_run_id)
    assert q is not None
    refusal = gates.can_waive(q.resolved_profile, {"severity": latest.severity}, payload.status)
    if refusal:
        return _error(422, "waiver_not_allowed", refusal)
    if payload.expires_at is not None and payload.expires_at.replace(
        tzinfo=payload.expires_at.tzinfo or UTC
    ) <= datetime.now(UTC):
        return _error(422, "invalid_expiry", "expires_at must be in the future.")
    previous = st.suppression
    st.suppression, st.reason, st.decided_by, st.decided_at = payload.status, payload.reason, user.id, datetime.now(UTC)
    st.expires_at = payload.expires_at
    audit.record(
        db,
        action=f"quality.finding.{payload.status}",
        resource_type="quality_finding",
        resource_id=fingerprint,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={
            "previous": previous,
            "reason": payload.reason[:500],
            "severity": latest.severity,
            "rule": latest.rule,
            "expires_at": payload.expires_at.isoformat() if payload.expires_at else None,
        },
    )
    db.commit()
    return _state_view(st)


@router.delete("/findings/{fingerprint}/suppression")
def revoke_suppression(
    fingerprint: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    st = _state(db, project, fingerprint)
    previous = st.suppression
    st.suppression, st.reason, st.decided_by, st.decided_at, st.expires_at = (
        "none",
        None,
        user.id,
        datetime.now(UTC),
        None,
    )
    audit.record(
        db,
        action="quality.finding.suppression_revoked",
        resource_type="quality_finding",
        resource_id=fingerprint,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"previous": previous},
    )
    db.commit()
    return _state_view(st)


# ── policies ─────────────────────────────────────────────────────────────────

PolicyKind = Literal["architecture", "profile_override"]


@router.get("/policies/{kind}")
def get_policy(kind: PolicyKind, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    p = qg.latest_policy(db, project.id, kind)
    if p is None:
        return {
            "kind": kind,
            "version": None,
            "document": architecture_policy.DEFAULT_POLICY if kind == "architecture" else None,
            "source": "default",
        }
    return {
        "kind": kind,
        "version": p.version,
        "document": p.document,
        "document_sha256": p.document_sha256,
        "created_by": p.created_by,
        "created_at": p.created_at.isoformat(),
        "source": "project",
    }


class PolicyDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: dict[str, Any]


@router.put("/policies/{kind}", status_code=201)
def put_policy(
    kind: PolicyKind,
    payload: PolicyDocument,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        if kind == "architecture":
            architecture_policy.parse(payload.document)
        else:
            profiles.ProfileOverride.model_validate(payload.document)
    except (architecture_policy.PolicyInvalid, ValidationError, ValueError) as exc:
        return _error(422, "invalid_policy", str(exc)[:1000])
    raw = json.dumps(payload.document, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > 256 * 1024:
        return _error(413, "policy_too_large", "Policy documents are limited to 256 KiB.")
    current = qg.latest_policy(db, project.id, kind)
    p = QualityPolicy(
        organization_id=project.organization_id,
        project_id=project.id,
        kind=kind,
        version=(current.version + 1) if current else 1,
        document=payload.document,
        document_sha256=hashlib.sha256(raw).hexdigest(),
        created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(p)
    db.flush()
    audit.record(
        db,
        action=f"quality.policy.{kind}.updated",
        resource_type="quality_policy",
        resource_id=p.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"version": p.version, "sha256": p.document_sha256},
    )
    db.commit()
    return {"kind": kind, "version": p.version, "document_sha256": p.document_sha256}


@router.post("/reconcile")
def reconcile(
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    registry: Registry = Depends(get_registry),
):
    """Crash recovery: resumes verification steps whose sandbox jobs finished while no wake-up was delivered."""
    return qg.reconcile(get_session_factory(), registry, project.id)
