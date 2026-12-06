"""
Delivery Platform API (Phase 9). Base: /v1/projects/{project_id}/delivery

Every route needs the service API key and a platform user (ADR-012: the
`dev_header` identity is an unverified development stub, not production
authentication). Project membership is checked everywhere; ids from other
projects return 404. Connecting repositories, registering targets,
environments and secret references, changing policy, approving change sets,
releases and deployments, and rolling back need an owner/admin and are
audited. Production deployments always need an admin. There is no route
through which an agent approves anything, and no route returns a secret value.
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
from src.boom.engine.api import get_registry
from src.config import get_settings
from src.delivery import changeset as changesets
from src.delivery import policy as dpolicy
from src.delivery.contracts import (
    STATES,
    TRANSITIONS,
    CaseCreate,
    DeliveryError,
    DeploymentCreate,
    EnvironmentCreate,
    IllegalTransition,
    ReleaseCreate,
    RepositoryCreate,
    SecretRefCreate,
    TargetCreate,
)
from src.delivery.credentials import validate_locator
from src.delivery.health import HealthError, validate_url
from src.delivery.models import (
    DeliveryApproval,
    DeliveryCase,
    DeliveryDeployment,
    DeliveryEnvironment,
    DeliveryPolicyRecord,
    DeliveryRelease,
    DeliveryReport,
    DeliveryRepository,
    DeliverySecretRef,
    DeliveryTarget,
)
from src.delivery.providers import ProviderError
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.database import get_session_factory
from src.platform.models import Project, User
from src.platform.services import audit, authorization
from src.platform.services.auth import get_current_user
from src.platform.services.errors import ForbiddenError, NotFoundError

from . import delivery as dw

router = APIRouter(
    prefix="/v1/projects/{project_id}/delivery", dependencies=[Depends(require_api_key)], tags=["delivery-platform"]
)


def _error(http_status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=http_status, content={"code": code, "detail": detail, **extra})


def _domain(exc: DeliveryError) -> JSONResponse:
    return _error(exc.status, exc.code.lower(), exc.message, **exc.details)


def _now() -> datetime:
    return datetime.now(UTC)


def _is_admin(db: Session, project: Project, user: User) -> bool:
    try:
        authorization.require_project_admin(db, project_id=project.id, user=user)
        return True
    except ForbiddenError:
        return False


def _get(db: Session, model: Any, project: Project, oid: str, label: str) -> Any:
    row = db.get(model, oid)
    if row is None or row.project_id != project.id:
        raise NotFoundError(f"{label} {oid} not found.")
    return row


def _case(db: Session, project: Project, case_id: str) -> DeliveryCase:
    c: DeliveryCase = _get(db, DeliveryCase, project, case_id, "Delivery case")
    if c.organization_id != project.organization_id:
        raise NotFoundError(f"Delivery case {case_id} not found.")
    return c


def _audit(db: Session, project: Project, user: User, action: str, rtype: str, rid: str, **meta: Any) -> None:
    audit.record(
        db,
        action=action,
        resource_type=rtype,
        resource_id=rid,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata=meta,
    )


# ── capabilities and policies ────────────────────────────────────────────────


@router.get("/capabilities")
def capabilities(project: Project = Depends(get_authorized_project)):
    s = get_settings()
    return {
        "repository_providers": {
            "github": {
                "available": True,
                "reads": "public metadata without a credential",
                "writes": "only with a credential reference resolved by a secret provider",
                "private_repositories": "available"
                if s.delivery_secret_provider != "disabled"
                else "unavailable (no secret provider configured)",
            },
            "fake": {"available": s.delivery_fake_providers, "live": False},
        },
        "deployment_providers": {"fake": {"available": s.delivery_fake_providers, "live": False}},
        "live_deployment_providers": [],
        "secret_provider": s.delivery_secret_provider,
        "build": {
            "ecosystems": ["python"],
            "artifact": "python-source-archive",
            "wheels": False,
            "sandbox_backend": s.sandbox_backend,
        },
        "force_push": False,
        "history_rewrite": False,
    }


class PolicyDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: dict[str, Any]


@router.get("/policies")
def list_policies(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    rows = (
        db.execute(
            select(DeliveryPolicyRecord)
            .where(DeliveryPolicyRecord.project_id == project.id)
            .order_by(DeliveryPolicyRecord.version)
        )
        .scalars()
        .all()
    )
    effective, version = dw.effective_policy(db, project.id)
    return {
        "default": dpolicy.DEFAULT_POLICY.view(),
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


@router.put("/policies", status_code=201)
def put_policy(
    payload: PolicyDocument,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        doc = dpolicy.DeliveryPolicy.model_validate(payload.document).view()
    except ValidationError as exc:
        return _error(422, "invalid_policy", str(exc)[:1000])
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    current = (
        db.execute(
            select(func.max(DeliveryPolicyRecord.version)).where(DeliveryPolicyRecord.project_id == project.id)
        ).scalar()
        or 0
    )
    rec = DeliveryPolicyRecord(
        organization_id=project.organization_id,
        project_id=project.id,
        version=current + 1,
        document=doc,
        document_sha256=hashlib.sha256(raw).hexdigest(),
        created_by=user.id,
        created_at=_now(),
    )
    db.add(rec)
    db.flush()
    _audit(
        db,
        project,
        user,
        "delivery.policy.updated",
        "delivery_policy",
        rec.id,
        version=rec.version,
        sha256=rec.document_sha256,
    )
    db.commit()
    return {"version": rec.version, "document_sha256": rec.document_sha256, "document": doc}


# ── repositories ─────────────────────────────────────────────────────────────


@router.post("/repositories", status_code=201)
def connect_repository(
    payload: RepositoryCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        row = dw.connect_repository(
            db, project_id=project.id, organization_id=project.organization_id, actor_id=user.id, req=payload
        )
    except (DeliveryError, ProviderError) as exc:
        db.rollback()
        if isinstance(exc, ProviderError):
            return _error(409, exc.code.lower(), exc.message)
        return _domain(exc)
    db.commit()
    return {**dw.repo_dict(row), "credential_ref_set": bool(row.credential_ref)}


@router.get("/repositories")
def list_repositories(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    rows = db.execute(
        select(DeliveryRepository)
        .where(DeliveryRepository.project_id == project.id)
        .order_by(DeliveryRepository.created_at)
    ).scalars()
    return {"items": [{**dw.repo_dict(r), "credential_ref_set": bool(r.credential_ref)} for r in rows]}


@router.get("/repositories/{repository_id}")
def get_repository(
    repository_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    r = _get(db, DeliveryRepository, project, repository_id, "Repository")
    return {**dw.repo_dict(r), "credential_ref_set": bool(r.credential_ref)}


@router.get("/repositories/{repository_id}/branches")
def list_branches(
    repository_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    r = _get(db, DeliveryRepository, project, repository_id, "Repository")
    try:
        branches = dw.provider_for(r).branches(r.owner, r.name)
    except ProviderError as exc:
        return _error(502 if exc.retryable else 409, exc.code.lower(), exc.message)
    return {
        "items": [
            {"name": b.name, "sha": b.sha, "protected": b.protected, "default": b.name == r.default_branch}
            for b in branches
        ]
    }


@router.post("/repositories/{repository_id}/revoke")
def revoke_repository(
    repository_id: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = _get(db, DeliveryRepository, project, repository_id, "Repository")
    r.status = "revoked"
    _audit(db, project, user, "delivery.repository.revoked", "delivery_repository", r.id, full_name=r.full_name)
    db.commit()
    return dw.repo_dict(r)


# ── targets, environments, secret references ─────────────────────────────────


def _target_view(t: DeliveryTarget) -> dict[str, Any]:
    return {**dw.target_dict(t), "status": t.status}


@router.post("/targets", status_code=201)
def create_target(
    payload: TargetCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.provider == "fake" and not get_settings().delivery_fake_providers:
        return _error(
            422, "provider_unavailable", "Fake providers are disabled; no live deployment provider is integrated."
        )
    if json.dumps(payload.config).lower().find("secret") >= 0 or json.dumps(payload.config).lower().find("token") >= 0:
        return _error(
            422, "secrets_not_allowed", "Target configuration must not contain secrets; use secret references."
        )
    if payload.health_url:
        try:
            validate_url(payload.health_url, payload.allowed_hosts, resolver=lambda h, p: ["93.184.216.34"])
        except HealthError as exc:
            if exc.code not in ("DNS_FAILED",):
                return _error(422, exc.code.lower(), exc.message)
    if db.execute(
        select(DeliveryTarget.id).where(DeliveryTarget.project_id == project.id, DeliveryTarget.name == payload.name)
    ).first():
        return _error(409, "target_exists", "A target with this name already exists.")
    t = DeliveryTarget(
        organization_id=project.organization_id,
        project_id=project.id,
        name=payload.name,
        provider=payload.provider,
        config=payload.config,
        allowed_hosts=[h.lower() for h in payload.allowed_hosts],
        health_url=payload.health_url,
        status="active",
        created_by=user.id,
    )
    db.add(t)
    db.flush()
    _audit(db, project, user, "delivery.target.created", "delivery_target", t.id, name=t.name, provider=t.provider)
    db.commit()
    return _target_view(t)


@router.get("/targets")
def list_targets(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return {
        "items": [
            _target_view(t)
            for t in db.execute(
                select(DeliveryTarget).where(DeliveryTarget.project_id == project.id).order_by(DeliveryTarget.name)
            ).scalars()
        ]
    }


def _env_view(e: DeliveryEnvironment) -> dict[str, Any]:
    return {
        "id": e.id,
        "name": e.name,
        "kind": e.kind,
        "target_id": e.target_id,
        "config_ref": e.config_ref,
        "requires_approval": e.requires_approval or e.kind == "production",
        "deployers": e.deployers,
        "rollback": e.rollback,
    }


@router.post("/environments", status_code=201)
def create_environment(
    payload: EnvironmentCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get(db, DeliveryTarget, project, payload.target_id, "Target")
    if payload.kind == "production" and (not payload.requires_approval or payload.deployers != "admins"):
        return _error(
            422, "production_requires_approval", "Production environments always require an explicit admin approval."
        )
    if db.execute(
        select(DeliveryEnvironment.id).where(
            DeliveryEnvironment.project_id == project.id, DeliveryEnvironment.name == payload.name
        )
    ).first():
        return _error(409, "environment_exists", "An environment with this name already exists.")
    e = DeliveryEnvironment(
        organization_id=project.organization_id,
        project_id=project.id,
        name=payload.name,
        kind=payload.kind,
        target_id=payload.target_id,
        config_ref=payload.config_ref,
        requires_approval=payload.requires_approval,
        deployers=payload.deployers,
        rollback=payload.rollback,
        created_by=user.id,
    )
    db.add(e)
    db.flush()
    _audit(db, project, user, "delivery.environment.created", "delivery_environment", e.id, name=e.name, kind=e.kind)
    db.commit()
    return _env_view(e)


@router.get("/environments")
def list_environments(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return {
        "items": [
            _env_view(e)
            for e in db.execute(
                select(DeliveryEnvironment)
                .where(DeliveryEnvironment.project_id == project.id)
                .order_by(DeliveryEnvironment.name)
            ).scalars()
        ]
    }


def _secret_view(s: DeliverySecretRef) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "environment_id": s.environment_id,
        "purpose": s.purpose,
        "provider": s.provider,
        "locator": s.locator,
        "access_count": s.access_count,
        "last_accessed_at": s.last_accessed_at.isoformat() if s.last_accessed_at else None,
        "value": None,
    }  # values are never stored or returned


@router.post("/secret-refs", status_code=201)
def create_secret_ref(
    payload: SecretRefCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    env: DeliveryEnvironment = _get(db, DeliveryEnvironment, project, payload.environment_id, "Environment")
    if payload.provider == "dev_env" and env.kind != "development":
        return _error(
            422,
            "dev_reference_not_allowed",
            "Development secret references can only be used by development environments.",
        )
    try:
        validate_locator(payload.provider, payload.locator)
    except ProviderError as exc:
        return _error(422, exc.code.lower(), exc.message)
    if payload.provider == "managed":
        from src.platform.secrets.models import PlatformSecret

        managed = db.get(PlatformSecret, payload.locator.split(":", 1)[1])
        if (
            managed is None
            or managed.organization_id != project.organization_id
            or managed.project_id not in (None, project.id)
            or managed.environment_id not in (None, env.id)
        ):
            return _error(404, "secret_not_found", "No such secret in this project and environment.")
        if managed.state != "active":
            return _error(409, "secret_revoked", "The secret was revoked and cannot be referenced.")
        if managed.purpose not in ("deployment", "other"):
            return _error(422, "secret_purpose_mismatch", f"The secret is for {managed.purpose}, not deployment.")
    if db.execute(
        select(DeliverySecretRef.id).where(
            DeliverySecretRef.environment_id == env.id, DeliverySecretRef.name == payload.name
        )
    ).first():
        return _error(409, "secret_ref_exists", "A reference with this name already exists for the environment.")
    s = DeliverySecretRef(
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=env.id,
        name=payload.name,
        purpose=payload.purpose,
        provider=payload.provider,
        locator=payload.locator,
        access_count=0,
        created_by=user.id,
    )
    db.add(s)
    db.flush()
    _audit(
        db,
        project,
        user,
        "delivery.secret_ref.created",
        "delivery_secret_ref",
        s.id,
        name=s.name,
        provider=s.provider,
        environment=env.name,
    )
    db.commit()
    return _secret_view(s)


@router.get("/secret-refs")
def list_secret_refs(project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return {
        "items": [
            _secret_view(s)
            for s in db.execute(
                select(DeliverySecretRef)
                .where(DeliverySecretRef.project_id == project.id)
                .order_by(DeliverySecretRef.name)
            ).scalars()
        ]
    }


@router.delete("/secret-refs/{ref_id}", status_code=204)
def delete_secret_ref(
    ref_id: str,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = _get(db, DeliverySecretRef, project, ref_id, "Secret reference")
    db.delete(s)
    _audit(db, project, user, "delivery.secret_ref.deleted", "delivery_secret_ref", ref_id, name=s.name)
    db.commit()
    return Response(status_code=204)


# ── cases ────────────────────────────────────────────────────────────────────


def _view(db: Session, c: DeliveryCase) -> dict[str, Any]:
    v = dw.case_view(c)
    v["approvals"] = [
        dw.approval_view(a)
        for a in db.execute(
            select(DeliveryApproval).where(DeliveryApproval.case_id == c.id).order_by(DeliveryApproval.created_at)
        ).scalars()
    ]
    v["releases"] = [
        {"id": r.id, "version": r.version, "state": r.state, "artifact_sha256": r.artifact_sha256}
        for r in db.execute(
            select(DeliveryRelease).where(DeliveryRelease.case_id == c.id).order_by(DeliveryRelease.created_at)
        ).scalars()
    ]
    v["deployments"] = [
        {"id": d.id, "kind": d.kind, "state": d.state, "environment_id": d.environment_id}
        for d in db.execute(
            select(DeliveryDeployment).where(DeliveryDeployment.case_id == c.id).order_by(DeliveryDeployment.created_at)
        ).scalars()
    ]
    return v


@router.post("/cases", status_code=202)
def create_case(
    payload: CaseCreate,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    try:
        case = dw.create_case(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            actor_id=user.id,
            req=payload,
            is_admin=_is_admin(db, project, user),
        )
    except DeliveryError as exc:
        db.rollback()
        return _domain(exc)
    return _view(db, case)


@router.get("/cases")
def list_cases(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    state: str | None = Query(None, max_length=30),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    if state and state not in STATES:
        return _error(422, "invalid_state", f"Unknown state {state}.")
    base = select(DeliveryCase).where(DeliveryCase.project_id == project.id)
    if state:
        base = base.where(DeliveryCase.state == state)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(DeliveryCase.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [dw.case_view(c) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/cases/{case_id}")
def get_case(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _view(db, _case(db, project, case_id))


@router.get("/cases/{case_id}/events")
def case_events(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return {"items": dw.events_of(db, _case(db, project, case_id).id)}


@router.get("/cases/{case_id}/changeset")
def get_changeset(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    include_diffs: bool = True,
):
    c = _case(db, project, case_id)
    art_id = (c.changeset or {}).get("artifact_id")
    row = artifacts.get_for_project(db, project.id, art_id) if art_id else None
    if row is None:
        raise NotFoundError("No change set has been computed (yet).")
    try:
        doc = json.loads(artifacts.read(db, row).data)
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored change set failed integrity verification.")
    if not include_diffs:
        doc.pop("diffs", None)
    return {**doc, "verified": changesets.changeset_hash(doc) == doc.get("changeset_sha256")}


class ChangesetDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    changeset_sha256: str = Field(min_length=64, max_length=64)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/cases/{case_id}/approval")
def approve_changeset(
    case_id: str,
    payload: ChangesetDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    if c.state != "AWAITING_APPROVAL" or c.stage != "repository":
        return _error(409, "not_awaiting_approval", "This delivery is not awaiting a change-set approval.")
    if payload.changeset_sha256 != c.changeset_sha256 or changesets.changeset_hash(c.changeset) != c.changeset_sha256:
        return _error(409, "changeset_mismatch", "The hash does not match the exact change set awaiting approval.")
    a = DeliveryApproval(
        case_id=c.id,
        project_id=project.id,
        stage="repository",
        subject_id=None,
        subject_sha256=str(c.changeset_sha256),
        decision=payload.decision,
        note=payload.note,
        decided_by=user.id,
        created_at=_now(),
    )
    db.add(a)
    db.flush()
    try:
        reason = f"change set {payload.decision}" + (f": {payload.note[:200]}" if payload.note else "")
        details = {"approval_id": a.id, "changeset_sha256": c.changeset_sha256}
        if payload.decision == "approved":
            dw.transition(
                db,
                c.id,
                "APPROVED",
                actor=f"user:{user.id}",
                reason=reason,
                expected="AWAITING_APPROVAL",
                details=details,
            )
        else:
            dw.transition(
                db,
                c.id,
                "REJECTED",
                actor=f"user:{user.id}",
                reason=reason,
                expected="AWAITING_APPROVAL",
                details=details,
                completed_at=_now(),
                outcome="REJECTED",
            )
    except (IllegalTransition, dw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    _audit(
        db,
        project,
        user,
        f"delivery.changeset.{payload.decision}",
        "delivery_case",
        c.id,
        changeset_sha256=c.changeset_sha256,
        branch=c.branch,
        files=(c.changeset or {}).get("summary"),
    )
    db.commit()
    dw.release_waiting(db, registry, c.validation_run_id, "approval", f"user:{user.id}")
    return {"approval": dw.approval_view(a), **_view(db, _case(db, project, case_id))}


@router.post("/cases/{case_id}/revalidate", status_code=202)
def revalidate(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    if c.state not in ("READY", "REJECTED", "NEEDS_HUMAN_REVIEW", "AWAITING_APPROVAL") or c.commit_sha:
        return _error(409, "invalid_state", f"A {c.state} delivery cannot be re-validated.")
    if c.state == "AWAITING_APPROVAL" and c.stage != "repository":
        return _error(409, "invalid_state", "Only repository-stage approvals can be re-validated.")
    from src.boom.engine.models import WorkflowRun

    old = db.get(WorkflowRun, c.validation_run_id or "")
    if old is not None and old.status not in ("succeeded", "failed", "cancelled"):
        from src.boom.engine import service as engine

        try:
            engine.cancel_run(db, registry, old.id, actor=f"user:{user.id}")
        except engine.InvalidRunState:
            db.rollback()
    run = dw.start_validation(db, registry, c, user.id)
    return {"run_id": run.id, **_view(db, _case(db, project, case_id))}


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="cancelled by a user", min_length=1, max_length=500)


@router.post("/cases/{case_id}/cancel")
def cancel(
    case_id: str,
    payload: CancelRequest | None = None,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    if "CANCELLED" not in TRANSITIONS.get(c.state, frozenset()):
        return _error(409, "invalid_state", f"A {c.state} delivery cannot be cancelled.")
    try:
        c = dw.cancel_case(
            db, registry, c.id, actor=f"user:{user.id}", reason=(payload.reason if payload else "cancelled by a user")
        )
    except (IllegalTransition, dw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    return _view(db, c)


@router.get("/cases/{case_id}/report")
def report(
    case_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    format: Literal["json", "markdown"] = "json",
    kind: Literal["repository", "release", "deployment", "live"] = "live",
):
    c = _case(db, project, case_id)
    if kind == "live":
        doc = dw.report_document(db, c.id)
        if format == "markdown":
            return PlainTextResponse(
                dw.render_markdown(doc),
                media_type="text/markdown; charset=utf-8",
                headers={"X-Content-Type-Options": "nosniff"},
            )
        return doc
    rep = db.execute(
        select(DeliveryReport)
        .where(DeliveryReport.case_id == c.id, DeliveryReport.format == format, DeliveryReport.kind == kind)
        .order_by(DeliveryReport.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    row = artifacts.get_for_project(db, project.id, rep.artifact_id) if rep else None
    if row is None:
        raise NotFoundError("No stored report of this kind (yet).")
    try:
        data = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored report failed integrity verification.")
    headers = {"X-Content-Type-Options": "nosniff", "X-Report-Sha256": row.sha256, "X-Report-Artifact-Id": row.id}
    if format == "markdown":
        return PlainTextResponse(data.decode("utf-8"), media_type="text/markdown; charset=utf-8", headers=headers)
    return JSONResponse(json.loads(data), headers=headers)


@router.get("/cases/{case_id}/reports")
def list_reports(case_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    c = _case(db, project, case_id)
    return {
        "items": [
            {
                "id": r.id,
                "kind": r.kind,
                "format": r.format,
                "artifact_id": r.artifact_id,
                "sha256": r.sha256,
                "created_at": r.created_at.isoformat(),
            }
            for r in db.execute(
                select(DeliveryReport).where(DeliveryReport.case_id == c.id).order_by(DeliveryReport.created_at)
            ).scalars()
        ]
    }


# ── releases ─────────────────────────────────────────────────────────────────


@router.post("/cases/{case_id}/releases", status_code=202)
def create_release(
    case_id: str,
    payload: ReleaseCreate,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    try:
        r = dw.create_release(db, registry, case=c, actor_id=user.id, req=payload)
    except DeliveryError as exc:
        db.rollback()
        return _domain(exc)
    return dw.release_view(r)


@router.get("/releases")
def list_releases(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
):
    return {
        "items": [
            dw.release_view(r)
            for r in db.execute(
                select(DeliveryRelease)
                .where(DeliveryRelease.project_id == project.id)
                .order_by(DeliveryRelease.created_at.desc())
                .limit(limit)
            ).scalars()
        ]
    }


@router.get("/releases/{release_id}")
def get_release(release_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return dw.release_view(_get(db, DeliveryRelease, project, release_id, "Release"))


@router.get("/releases/{release_id}/provenance")
def get_provenance(release_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    r = _get(db, DeliveryRelease, project, release_id, "Release")
    art_id = (r.provenance or {}).get("provenance_artifact_id")
    row = artifacts.get_for_project(db, project.id, art_id) if art_id else None
    if row is None:
        raise NotFoundError("No provenance has been recorded (yet).")
    try:
        return json.loads(artifacts.read(db, row).data)
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The provenance document failed integrity verification.")


@router.get("/releases/{release_id}/artifact")
def download_artifact(
    release_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    r = _get(db, DeliveryRelease, project, release_id, "Release")
    row = artifacts.get_for_project(db, project.id, r.artifact_id or "")
    if row is None:
        raise NotFoundError("The release has no artifact (yet).")
    try:
        data = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The artifact failed integrity verification.")
    if hashlib.sha256(data).hexdigest() != r.artifact_sha256:
        return _error(409, "artifact_hash_mismatch", "The artifact does not match the release's recorded hash.")
    return Response(
        content=data,
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="source-{r.version}.tar.gz"',
            "X-Artifact-Sha256": r.artifact_sha256,
            "X-Content-Type-Options": "nosniff",
        },
    )


class ReleaseDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_sha256: str = Field(min_length=64, max_length=64)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/releases/{release_id}/approval")
def approve_release(
    release_id: str,
    payload: ReleaseDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r: DeliveryRelease = _get(db, DeliveryRelease, project, release_id, "Release")
    if r.state != "ready":
        return _error(409, "release_not_ready", f"A {r.state} release cannot be approved.")
    if payload.artifact_sha256 != r.artifact_sha256:
        return _error(409, "artifact_mismatch", "The hash does not match the release artifact.")
    a = DeliveryApproval(
        case_id=r.case_id,
        project_id=project.id,
        stage="release",
        subject_id=r.id,
        subject_sha256=str(r.artifact_sha256),
        decision="approved",
        note=payload.note,
        decided_by=user.id,
        created_at=_now(),
    )
    db.add(a)
    r.state, r.approved_by, r.approved_at = "approved", user.id, _now()
    _audit(
        db,
        project,
        user,
        "delivery.release.approved",
        "delivery_release",
        r.id,
        version=r.version,
        artifact_sha256=r.artifact_sha256,
    )
    db.commit()
    return dw.release_view(r)


# ── deployments ──────────────────────────────────────────────────────────────


@router.post("/cases/{case_id}/deployments", status_code=202)
def create_deployment(
    case_id: str,
    payload: DeploymentCreate,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    c = _case(db, project, case_id)
    env = _get(db, DeliveryEnvironment, project, payload.environment_id, "Environment")
    if (env.kind == "production" or env.deployers == "admins") and not _is_admin(db, project, user):
        return _error(403, "forbidden", f"Deploying to {env.name} needs the owner or admin role.")
    try:
        d = dw.create_deployment(db, registry, case=c, actor_id=user.id, req=payload)
    except DeliveryError as exc:
        db.rollback()
        return _domain(exc)
    return dw.deployment_view(d)


@router.get("/deployments")
def list_deployments(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    environment_id: str | None = Query(None, max_length=36),
    limit: int = Query(50, ge=1, le=200),
):
    stmt = select(DeliveryDeployment).where(DeliveryDeployment.project_id == project.id)
    if environment_id:
        stmt = stmt.where(DeliveryDeployment.environment_id == environment_id)
    return {
        "items": [
            dw.deployment_view(d)
            for d in db.execute(stmt.order_by(DeliveryDeployment.created_at.desc()).limit(limit)).scalars()
        ]
    }


@router.get("/deployments/{deployment_id}")
def get_deployment(
    deployment_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    return dw.deployment_view(_get(db, DeliveryDeployment, project, deployment_id, "Deployment"))


class DeploymentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    plan_sha256: str = Field(min_length=64, max_length=64)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/deployments/{deployment_id}/approval")
def approve_deployment(
    deployment_id: str,
    payload: DeploymentDecision,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    d: DeliveryDeployment = _get(db, DeliveryDeployment, project, deployment_id, "Deployment")
    c = _case(db, project, d.case_id)
    if d.state != "awaiting_approval" or c.state != "AWAITING_APPROVAL" or c.current_deployment_id != d.id:
        return _error(409, "not_awaiting_approval", "This deployment is not awaiting approval.")
    from src.intelligence.contracts import sha256_hex

    if payload.plan_sha256 != d.plan_sha256 or sha256_hex(d.plan) != d.plan_sha256:
        return _error(409, "plan_mismatch", "The hash does not match the exact deployment plan awaiting approval.")
    a = DeliveryApproval(
        case_id=c.id,
        project_id=project.id,
        stage="deployment",
        subject_id=d.id,
        subject_sha256=d.plan_sha256,
        decision=payload.decision,
        note=payload.note,
        decided_by=user.id,
        created_at=_now(),
    )
    db.add(a)
    db.flush()
    approved = payload.decision == "approved"
    try:
        # A rejected deployment returns the case to where it was deployable from (nothing was deployed).
        target = "APPROVED" if approved else "REJECTED"
        dw.transition(
            db,
            c.id,
            target,
            actor=f"user:{user.id}",
            reason=f"deployment to {d.plan['environment']['name']} {payload.decision}"
            + (f": {payload.note[:200]}" if payload.note else ""),
            expected="AWAITING_APPROVAL",
            details={"approval_id": a.id, "plan_sha256": d.plan_sha256},
        )
    except (IllegalTransition, dw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    d.state = "approved" if approved else "rejected"
    if approved:
        d.approval_id = a.id
    _audit(
        db,
        project,
        user,
        f"delivery.deployment.{payload.decision}",
        "delivery_deployment",
        d.id,
        plan_sha256=d.plan_sha256,
        environment=d.plan["environment"]["name"],
    )
    db.commit()
    dw.release_waiting(db, registry, d.run_id, "approval", f"user:{user.id}")
    return {"approval": dw.approval_view(a), **dw.deployment_view(d)}


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=500)


@router.post("/deployments/{deployment_id}/rollback")
def rollback(
    deployment_id: str,
    payload: RollbackRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    d: DeliveryDeployment = _get(db, DeliveryDeployment, project, deployment_id, "Deployment")
    db.add(
        DeliveryApproval(
            case_id=d.case_id,
            project_id=project.id,
            stage="rollback",
            subject_id=d.id,
            subject_sha256=d.plan_sha256,
            decision="approved",
            note=payload.reason,
            decided_by=user.id,
            created_at=_now(),
        )
    )
    try:
        rb = dw.perform_rollback(db, d.id, actor=f"user:{user.id}", reason=f"rollback: {payload.reason}")
    except (DeliveryError, ProviderError) as exc:
        db.rollback()
        if isinstance(exc, ProviderError):
            return _error(409, exc.code.lower(), exc.message)
        return _domain(exc)
    except (IllegalTransition, dw.StaleState) as exc:
        db.rollback()
        return _error(409, "invalid_state", str(exc))
    dw.store_report(db, d.case_id, "deployment")
    db.commit()
    return {
        "rollback": dw.deployment_view(rb),
        "limitations": dw.ROLLBACK_LIMITATIONS,
        "case": dw.case_view(_case(db, project, d.case_id)),
    }


@router.post("/deployments/{deployment_id}/health")
def recheck_health(
    deployment_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    d: DeliveryDeployment = _get(db, DeliveryDeployment, project, deployment_id, "Deployment")
    target = db.get(DeliveryTarget, d.target_id)
    if target is None or not d.provider_deployment_id:
        return _error(409, "not_deployed", "This deployment has no provider deployment to check.")
    return dw.run_health(target, d.provider_deployment_id)


# ── history and reconcile ────────────────────────────────────────────────────


@router.get("/history")
def history(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
):
    cases = (
        db.execute(
            select(DeliveryCase)
            .where(DeliveryCase.project_id == project.id)
            .order_by(DeliveryCase.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {"items": [{"case": dw.case_view(c), "history": dw.events_of(db, c.id)} for c in cases]}


@router.post("/reconcile")
def reconcile(project: Project = Depends(get_admin_project), registry: Registry = Depends(get_registry)):
    return dw.reconcile(get_session_factory(), registry, project.id)
