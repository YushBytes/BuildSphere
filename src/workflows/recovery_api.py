"""
Recovery Engine API (Phase 8). Base: /v1/projects/{project_id}/recovery

Every route needs the service API key and a platform user (ADR-012: the
`dev_header` identity is an unverified development stub, not production
authentication). Project membership is checked everywhere; ids from other
projects return 404. Approving, starting, rolling back and changing policy
need an owner/admin and are audited. There is no route through which an
agent approves anything. Long-running work runs in Boom.
"""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import get_registry
from src.boom.engine.models import WorkflowEvent
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.database import get_session_factory
from src.platform.models import Project, User
from src.platform.services import audit, authorization
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError
from src.recovery import policy as rpolicy
from src.recovery.contracts import CaseFromQuality, IllegalTransition, ManualCase, RecoveryError
from src.recovery.models import (
    RecoveryApproval,
    RecoveryAttempt,
    RecoveryCase,
    RecoveryLink,
    RecoveryPolicyRecord,
    RecoveryProposal,
    RecoveryReport,
)
from src.sandbox.models import SandboxWorkspace

from . import recovery as rw

router = APIRouter(
    prefix="/v1/projects/{project_id}/recovery", dependencies=[Depends(require_api_key)], tags=["recovery-engine"]
)


def _error(http_status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=http_status, content={"code": code, "detail": detail, **extra})


def _case(db: Session, project: Project, case_id: str) -> RecoveryCase:
    c = db.get(RecoveryCase, case_id)
    if c is None or c.project_id != project.id or c.organization_id != project.organization_id:
        raise NotFoundError(f"Recovery case {case_id} not found.")
    return c


def _proposal(db: Session, case: RecoveryCase, proposal_id: str) -> RecoveryProposal:
    p = db.get(RecoveryProposal, proposal_id)
    if p is None or p.case_id != case.id:
        raise NotFoundError(f"Proposal {proposal_id} not found.")
    return p


def _latest_attempt(db: Session, case: RecoveryCase) -> RecoveryAttempt | None:
    return db.execute(
        select(RecoveryAttempt)
        .where(RecoveryAttempt.case_id == case.id)
        .order_by(RecoveryAttempt.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _view(db: Session, c: RecoveryCase) -> dict[str, Any]:
    v = rw.case_view(c)
    v["proposals"] = [
        {"id": p.id, "revision": p.revision, "status": p.status, "risk": p.risk, "proposal_sha256": p.proposal_sha256}
        for p in db.execute(
            select(RecoveryProposal).where(RecoveryProposal.case_id == c.id).order_by(RecoveryProposal.revision)
        ).scalars()
    ]
    v["attempts"] = [
        {
            "id": a.id,
            "status": a.status,
            "outcome": a.outcome,
            "run_id": a.run_id,
            "repaired_revision_sha256": a.repaired_revision_sha256,
            "verification_quality_run_id": a.verification_quality_run_id,
        }
        for a in db.execute(
            select(RecoveryAttempt).where(RecoveryAttempt.case_id == c.id).order_by(RecoveryAttempt.created_at)
        ).scalars()
    ]
    return v


def _completed(now: datetime, done: bool) -> dict[str, Any]:
    return {"completed_at": now} if done else {}


def _domain_error(exc: RecoveryError) -> JSONResponse:
    return _error(exc.status, exc.code.lower(), exc.message)


# ── policies ─────────────────────────────────────────────────────────────────


@router.get("/policies")
def list_policies(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    rows = (
        db.execute(
            select(RecoveryPolicyRecord)
            .where(RecoveryPolicyRecord.project_id == project.id)
            .order_by(RecoveryPolicyRecord.version)
        )
        .scalars()
        .all()
    )
    effective, version = rw.effective_policy(db, project.id)
    return {
        "default": rpolicy.DEFAULT_POLICY.view(),
        "effective": effective,
        "effective_version": version,
        "versions": [
            {
                "version": r.version,
                "document": r.document,
                "document_sha256": r.document_sha256,
                "created_by": r.created_by,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


class PolicyDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: dict[str, Any]


@router.put("/policies", status_code=201)
def put_policy(
    payload: PolicyDocument,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed = rpolicy.RecoveryPolicy.model_validate(payload.document)
    except ValidationError as exc:
        return _error(422, "invalid_policy", str(exc)[:1000])
    doc = parsed.view()
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    current = (
        db.execute(
            select(func.max(RecoveryPolicyRecord.version)).where(RecoveryPolicyRecord.project_id == project.id)
        ).scalar()
        or 0
    )
    rec = RecoveryPolicyRecord(
        organization_id=project.organization_id,
        project_id=project.id,
        version=current + 1,
        document=doc,
        document_sha256=hashlib.sha256(raw).hexdigest(),
        created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(rec)
    db.flush()
    audit.record(
        db,
        action="recovery.policy.updated",
        resource_type="recovery_policy",
        resource_id=rec.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"version": rec.version, "sha256": rec.document_sha256},
    )
    db.commit()
    return {"version": rec.version, "document_sha256": rec.document_sha256, "document": doc}


# ── cases ────────────────────────────────────────────────────────────────────


@router.post("/cases/from-quality", status_code=202)
def create_from_quality(
    payload: CaseFromQuality,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    try:
        case = rw.case_from_quality(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            actor_id=user.id,
            quality_run_id=payload.quality_run_id,
            finding_ids=payload.finding_ids,
            check_ids=payload.check_ids,
            description=payload.description,
        )
    except RecoveryError as exc:
        db.rollback()
        return _domain_error(exc)
    return _view(db, case)


@router.post("/cases", status_code=202)
def create_manual(
    payload: ManualCase,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    try:
        case = rw.manual_case(
            db, registry, project_id=project.id, organization_id=project.organization_id, actor_id=user.id, req=payload
        )
    except RecoveryError as exc:
        db.rollback()
        return _domain_error(exc)
    return _view(db, case)


@router.get("/cases")
def list_cases(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    state: str | None = Query(None, max_length=30),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(RecoveryCase).where(RecoveryCase.project_id == project.id)
    if state:
        base = base.where(RecoveryCase.state == state)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(RecoveryCase.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [rw.case_view(c) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/cases/{case_id}")
def get_case(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _view(db, _case(db, project, case_id))


@router.get("/cases/{case_id}/diagnosis")
def get_diagnosis(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    if not c.classification:
        return _error(409, "not_diagnosed", "The case has not been classified yet.", state=c.state)
    return {"state": c.state, "classification": c.classification, "diagnosis": c.diagnosis or None}


# ── proposals ────────────────────────────────────────────────────────────────


@router.post("/cases/{case_id}/proposals", status_code=202)
def regenerate(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    if not c.diagnosis:
        return _error(409, "not_diagnosed", "The case has no diagnosis yet.")
    if c.proposals_generated >= int(c.policy["max_repair_attempts"]):
        return _error(409, "attempt_limit", f"The policy allows {c.policy['max_repair_attempts']} proposals.")
    try:
        rw.transition(db, c.id, "ANALYZING", actor=f"user:{user.id}", reason="new proposal requested")
    except (IllegalTransition, rw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    for p in db.execute(
        select(RecoveryProposal).where(
            RecoveryProposal.case_id == c.id, RecoveryProposal.status.in_(("ready", "approved"))
        )
    ).scalars():
        rw.invalidate_approvals(db, p.id, "a new proposal was requested")
    db.commit()
    run, _ = engine.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=rw.PROPOSAL,
        run_input={"case_id": c.id},
        actor_id=user.id,
        idempotency_key=f"recovery-proposal:{c.id}:{c.proposals_generated + 1}",
    )
    db.expire_all()
    return {"run_id": run.id, **_view(db, _case(db, project, case_id))}


@router.get("/cases/{case_id}/proposals")
def list_proposals(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    rows = db.execute(
        select(RecoveryProposal).where(RecoveryProposal.case_id == c.id).order_by(RecoveryProposal.revision)
    ).scalars()
    return {"items": [rw.proposal_view(p) for p in rows]}


@router.get("/cases/{case_id}/proposals/{proposal_id}")
def get_proposal(
    case_id: str, proposal_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    c = _case(db, project, case_id)
    p = _proposal(db, c, proposal_id)
    view = rw.proposal_view(p, full=True)
    row = artifacts.get_for_project(db, project.id, p.artifact_id or "")
    if row is not None:
        try:
            view["diffs"] = json.loads(artifacts.read(db, row).data).get("diffs", {})
        except artifacts.ArtifactIntegrityError:
            return _error(409, "artifact_integrity_failed", "The stored proposal failed verification.")
    view["approvals"] = [
        rw.approval_view(a)
        for a in db.execute(
            select(RecoveryApproval).where(RecoveryApproval.proposal_id == p.id).order_by(RecoveryApproval.created_at)
        ).scalars()
    ]
    view["hash_valid"] = rw.recompute_hash(p) == p.proposal_sha256
    return view


@router.post("/cases/{case_id}/proposals/{proposal_id}/request-approval")
def request_approval(
    case_id: str,
    proposal_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = _case(db, project, case_id)
    p = _proposal(db, c, proposal_id)
    if p.id != c.current_proposal_id or p.status != "ready":
        return _error(409, "proposal_not_current", "Only the current, ready proposal can be submitted for approval.")
    try:
        rw.transition(
            db,
            c.id,
            "AWAITING_APPROVAL",
            actor=f"user:{user.id}",
            reason="approval requested",
            expected="PROPOSAL_READY",
            details={"proposal_id": p.id, "proposal_sha256": p.proposal_sha256, "risk": p.risk},
        )
    except (IllegalTransition, rw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    db.commit()
    return _view(db, _case(db, project, case_id))


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    proposal_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    acknowledge_high_risk: bool = False
    note: str | None = Field(default=None, max_length=2000)


@router.post("/cases/{case_id}/proposals/{proposal_id}/approval")
def decide(
    case_id: str,
    proposal_id: str,
    payload: ApprovalDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = _case(db, project, case_id)
    p = _proposal(db, c, proposal_id)
    if c.state != "AWAITING_APPROVAL" or p.id != c.current_proposal_id or p.status != "ready":
        return _error(409, "not_awaiting_approval", "This proposal is not awaiting approval.")
    if payload.proposal_sha256 != p.proposal_sha256 or rw.recompute_hash(p) != p.proposal_sha256:
        return _error(409, "proposal_mismatch", "The hash does not match the exact proposal awaiting approval.")
    base = db.get(SandboxWorkspace, c.base_workspace_id)
    if base is None or base.revision_sha256 != p.base_revision_sha256:
        return _error(409, "stale_proposal", "The base revision changed; request a new proposal.")
    if payload.decision == "approved":
        if p.risk == "PROHIBITED":
            return _error(422, "prohibited_repair", "Prohibited repairs can never be approved.")
        if p.risk == "HIGH" and not payload.acknowledge_high_risk:
            return _error(
                422,
                "high_risk_acknowledgement_required",
                "High-risk repairs need acknowledge_high_risk=true.",
                risk_reasons=p.risk_reasons,
            )
    now = datetime.now(UTC)
    approval = RecoveryApproval(
        case_id=c.id,
        proposal_id=p.id,
        project_id=project.id,
        decision=payload.decision,
        proposal_sha256=p.proposal_sha256,
        acknowledged_high_risk=payload.acknowledge_high_risk,
        note=payload.note,
        decided_by=user.id,
        created_at=now,
    )
    db.add(approval)
    p.status = "approved" if payload.decision == "approved" else "rejected"
    db.flush()
    try:
        rw.transition(
            db,
            c.id,
            "APPROVED" if payload.decision == "approved" else "REJECTED",
            actor=f"user:{user.id}",
            reason=f"proposal r{p.revision} {payload.decision}" + (f": {payload.note[:200]}" if payload.note else ""),
            expected="AWAITING_APPROVAL",
            details={
                "proposal_id": p.id,
                "proposal_sha256": p.proposal_sha256,
                "approval_id": approval.id,
                "risk": p.risk,
                "acknowledged_high_risk": payload.acknowledge_high_risk,
            },
            **_completed(now, payload.decision == "rejected"),
        )
    except (IllegalTransition, rw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    audit.record(
        db,
        action=f"recovery.proposal.{payload.decision}",
        resource_type="recovery_proposal",
        resource_id=p.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={
            "proposal_sha256": p.proposal_sha256,
            "risk": p.risk,
            "files": [f["path"] for f in p.files],
            "acknowledged_high_risk": payload.acknowledge_high_risk,
        },
    )
    if payload.decision == "rejected":
        rw.store_report(db, c.id, "decision", None)
    db.commit()
    return {"approval": rw.approval_view(approval), **_view(db, _case(db, project, case_id))}


@router.post("/cases/{case_id}/start", status_code=202)
def start_repair(
    case_id: str,
    response: Response,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    p = db.get(RecoveryProposal, c.current_proposal_id or "")
    approval = db.execute(
        select(RecoveryApproval)
        .where(
            RecoveryApproval.proposal_id == (p.id if p else ""),
            RecoveryApproval.decision == "approved",
            RecoveryApproval.invalidated_at.is_(None),
        )
        .order_by(RecoveryApproval.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if (
        c.state != "APPROVED"
        or p is None
        or p.status != "approved"
        or approval is None
        or approval.proposal_sha256 != p.proposal_sha256
    ):
        existing = _latest_attempt(db, c)
        if existing is not None and c.state not in ("APPROVED",):
            response.status_code = 200
            return {"attempt": rw.attempt_view(existing), **_view(db, c)}
        return _error(409, "not_approved", "Only an approved, current proposal can be applied.")
    run, created = engine.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=rw.REPAIR,
        run_input={"case_id": c.id, "approval_id": approval.id},
        actor_id=user.id,
        idempotency_key=f"recovery-repair:{approval.id}",
    )
    attempt = db.execute(select(RecoveryAttempt).where(RecoveryAttempt.run_id == run.id)).scalar_one_or_none()
    if attempt is None:
        attempt = RecoveryAttempt(
            case_id=c.id,
            proposal_id=p.id,
            approval_id=approval.id,
            project_id=project.id,
            run_id=run.id,
            status="running",
            comparison={},
            evidence={},
            rollback={},
        )
        db.add(attempt)
        audit.record(
            db,
            action="recovery.repair.started",
            resource_type="recovery_case",
            resource_id=c.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user.id,
            metadata={"proposal_sha256": p.proposal_sha256, "run_id": run.id},
        )
        db.commit()
    response.status_code = 202 if created else 200
    return {"attempt": rw.attempt_view(attempt), **_view(db, _case(db, project, case_id))}


@router.post("/cases/{case_id}/cancel")
def cancel(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    authorization.require_initiator_or_admin(db, project=project, user=user, created_by=c.created_by, action="cancel")
    try:
        rw.cancel_case(db, registry, c.id, actor=f"user:{user.id}", reason="cancelled by a person")
    except (IllegalTransition, rw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    return _view(db, _case(db, project, case_id))


# ── results ──────────────────────────────────────────────────────────────────


@router.get("/cases/{case_id}/events")
def events(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    runs = [
        r
        for r in {
            c.analysis_run_id,
            *[a.run_id for a in db.execute(select(RecoveryAttempt).where(RecoveryAttempt.case_id == c.id)).scalars()],
            *[r for (r,) in db.execute(select(RecoveryLink.run_id).where(RecoveryLink.case_id == c.id))],
        }
        if r
    ]
    run_events = [
        {
            "run_id": e.run_id,
            "seq": e.seq,
            "type": e.event_type,
            "actor": e.actor,
            "payload": e.payload,
            "at": e.created_at.isoformat(),
        }
        for e in db.execute(
            select(WorkflowEvent)
            .where(WorkflowEvent.run_id.in_(runs))
            .order_by(WorkflowEvent.created_at, WorkflowEvent.seq)
        ).scalars()
    ]
    return {"state_history": rw.events_of(db, c.id), "run_events": run_events}


@router.get("/cases/{case_id}/files")
def changed_files(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    attempt = _latest_attempt(db, c)
    p = db.get(RecoveryProposal, attempt.proposal_id if attempt else (c.current_proposal_id or ""))
    if p is None:
        raise NotFoundError("No proposal exists for this case.")
    diffs: dict[str, str] = {}
    row = artifacts.get_for_project(db, project.id, p.artifact_id or "")
    if row is not None:
        diffs = json.loads(artifacts.read(db, row).data).get("diffs", {})
    return {
        "proposal_id": p.id,
        "applied": bool(attempt and attempt.repaired_revision_sha256),
        "base_revision_sha256": p.base_revision_sha256,
        "repaired_revision_sha256": attempt.repaired_revision_sha256 if attempt else None,
        "rolled_back": bool(attempt and attempt.rollback.get("done")),
        "files": [{**f, "diff": diffs.get(f["path"])} for f in p.files],
    }


@router.get("/cases/{case_id}/verification")
def verification(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    a = _latest_attempt(db, c)
    if a is None:
        raise NotFoundError("No repair attempt exists for this case.")
    return {
        "attempt_id": a.id,
        "state": c.state,
        "outcome": a.outcome,
        "verification_quality_run_id": a.verification_quality_run_id,
        "repaired_revision_sha256": a.repaired_revision_sha256,
        "gate": (a.comparison or {}).get("head_gate"),
        "targets": (a.comparison or {}).get("targets"),
        "reasons": (a.evidence or {}).get("outcome_reasons"),
        "evidence": a.evidence,
    }


@router.get("/cases/{case_id}/comparison")
def comparison(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    a = _latest_attempt(db, c)
    if a is None or not a.comparison:
        return _error(409, "not_compared", "No baseline comparison exists yet.")
    return a.comparison


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=2000)


@router.post("/cases/{case_id}/rollback")
def rollback(
    case_id: str,
    payload: RollbackRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = _case(db, project, case_id)
    try:
        record = rw.rollback_attempt(db, c.id, actor=f"user:{user.id}", reason=payload.reason)
    except RecoveryError as exc:
        db.rollback()
        return _domain_error(exc)
    except (IllegalTransition, rw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    attempt = _latest_attempt(db, c)
    rw.store_report(db, c.id, "rollback", attempt.id if attempt else None)
    db.commit()
    return {"rollback": record, **_view(db, _case(db, project, case_id))}


@router.get("/cases/{case_id}/report")
def report(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    format: Literal["json", "markdown"] = "json",
    kind: Literal["analysis", "repair", "rollback", "decision"] | None = None,
):
    c = _case(db, project, case_id)
    stmt = select(RecoveryReport).where(RecoveryReport.case_id == c.id, RecoveryReport.format == format)
    if kind:
        stmt = stmt.where(RecoveryReport.kind == kind)
    rep = db.execute(stmt.order_by(RecoveryReport.created_at.desc()).limit(1)).scalar_one_or_none()
    row = artifacts.get_for_project(db, project.id, rep.artifact_id) if rep else None
    if row is None:
        raise NotFoundError("No report is available (yet).")
    try:
        data = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored report failed integrity verification.")
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Report-Sha256": row.sha256,
        "X-Report-Artifact-Id": row.id,
        "X-Report-Kind": rep.kind if rep else "",
    }
    if format == "markdown":
        return PlainTextResponse(data.decode("utf-8"), media_type="text/markdown; charset=utf-8", headers=headers)
    return JSONResponse(json.loads(data), headers=headers)


@router.get("/history")
def history(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
):
    cases = (
        db.execute(
            select(RecoveryCase)
            .where(RecoveryCase.project_id == project.id)
            .order_by(RecoveryCase.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "case": rw.case_view(c),
                "history": rw.events_of(db, c.id),
                "attempts": [
                    rw.attempt_view(a)
                    for a in db.execute(
                        select(RecoveryAttempt)
                        .where(RecoveryAttempt.case_id == c.id)
                        .order_by(RecoveryAttempt.created_at)
                    ).scalars()
                ],
            }
            for c in cases
        ]
    }


@router.post("/reconcile")
def reconcile(project: Project = Depends(get_admin_project), registry: Registry = Depends(get_registry)):
    return rw.reconcile(get_session_factory(), registry, project.id)
