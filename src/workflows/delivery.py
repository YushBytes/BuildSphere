"""
Delivery Platform on Boom (Phase 9, ADR-018).

repository_delivery@1   validate -> approval -> apply -> commit -> push -> report
release_workflow@1      prepare -> build -> collect -> report
deployment_workflow@1   plan -> approval -> deploy -> verify -> report

- A delivery case is bound to one Quality Guardian run (its exact revision and
  latest gate decision) and, optionally, a VERIFIED recovery case. Eligibility
  is deterministic; no LLM or agent participates in any decision.
- The change set is computed against the target branch as it is now; conflicts
  stop the delivery. A person (owner/admin) approves the exact change-set hash.
  Before writing, the target head is re-checked; a moved head invalidates the
  approval. Commits are verified object by object (parent, every path's git blob
  id, no other path changed); pushes are fast-forward only, never forced.
- Builds run only in the Assembly Sandbox on the verified revision; the artifact
  is accepted only after its hash and every archived file are re-verified.
- Deployments go through a provider-neutral interface; production always needs
  an explicit admin approval of the exact deployment plan. Secrets are resolved
  through the credential boundary at use time (fail closed without a provider).
  Health is verified (INCOMPLETE when no check is available, never success).
- Waiting steps suspend (no worker held) and are woken by the API decision or the
  run-finished hook; reconcile recovers misses. Every state change is
  compare-and-set, recorded in delivery_events, emitted and audited.
"""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from src.boom.engine import (
    GateDecision,
    TaskCancelled,
    TaskContext,
    TaskFailure,
    TaskOutcome,
    TaskSpec,
    TaskSuspended,
    WorkflowDefinition,
    states,
)
from src.boom.engine import service as boom
from src.boom.engine.models import Task, WorkflowRun
from src.config import get_settings
from src.delivery import build as builds
from src.delivery import changeset as changesets
from src.delivery import eligibility, release
from src.delivery import health as healthcheck
from src.delivery import policy as dpolicy
from src.delivery.contracts import (
    COMMIT_TRAILER,
    DELIVERY_VERSION,
    SCHEMA_REPORT,
    DeliveryError,
    check_transition,
)
from src.delivery.credentials import get_secret_provider
from src.delivery.fakes import deployment_provider
from src.delivery.github import repository_provider
from src.delivery.models import (
    DeliveryApproval,
    DeliveryCase,
    DeliveryDeployment,
    DeliveryEnvironment,
    DeliveryEvent,
    DeliveryLink,
    DeliveryPolicyRecord,
    DeliveryRelease,
    DeliveryReport,
    DeliveryRepository,
    DeliverySecretRef,
    DeliveryTarget,
)
from src.delivery.providers import FileChange, ProviderError
from src.intelligence.contracts import canonical_bytes, sha256_hex
from src.platform.artifacts import service as artifacts
from src.platform.services import audit
from src.project_intel.models import SnapshotFile
from src.project_intel.service import BlobStore, ImportFailure
from src.quality.models import QualityEvidence, QualityGateDecision, QualityRun
from src.recovery import baseline
from src.recovery.contracts import RecoveryError
from src.recovery.models import RecoveryApproval, RecoveryAttempt, RecoveryCase
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import TERMINAL_JOB_STATES, SandboxJob

from .project_intel import _fenced
from .sandbox import WORKFLOW as SANDBOX_WORKFLOW
from .sandbox import cancel_job, create_execution

logger = logging.getLogger("buildsphere.delivery")
REPOSITORY = "repository_delivery"
RELEASE = "release_workflow"
DEPLOYMENT = "deployment_workflow"
WORKFLOWS = (REPOSITORY, RELEASE, DEPLOYMENT)
MAX_BLOB = 10 * 1024 * 1024
ROLLBACK_LIMITATIONS = [
    "Repository commits are never reverted automatically (no history rewrite); revert through a new delivery.",
    "Database and data migrations performed by the deployed application are not rolled back.",
    "External side effects of the failed deployment (messages sent, caches, third-party calls) are not undone.",
]
# Tests replace this (resolver/fetcher injection); production uses the SSRF-guarded checker as is.
HTTP_HEALTH_CHECK: Callable[..., dict[str, Any]] = healthcheck.check


def _now() -> datetime:
    return datetime.now(UTC)


def _t(
    key: str, task_type: str, after: tuple[str, ...], *, attempts: int = 3, timeout: int = 600, total: int | None = None
) -> TaskSpec:
    return TaskSpec(
        key,
        f"delivery.{task_type}",
        depends_on=tuple((a, "succeeded") for a in after),
        max_attempts=attempts,
        attempt_timeout_seconds=timeout,
        total_timeout_seconds=total or timeout * 3,
        retry_base_seconds=5.0,
        retry_cap_seconds=60.0,
    )


def repository_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        REPOSITORY,
        1,
        (
            _t("validate", "validate", ()),
            _t("approval", "repository_approval", ("validate",), total=30 * 24 * 3600),
            _t("apply", "apply", ("approval",)),
            _t("commit", "commit", ("apply",)),
            _t("push", "push", ("commit",)),
            _t("report", "repository_report", ("push",)),
        ),
        description="Delivery Platform: verified change set -> approved commit on a delivery branch",
    )


def release_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        RELEASE,
        1,
        (
            _t("prepare", "release_prepare", ()),
            _t("build", "build", ("prepare",), total=4 * 3600),
            _t("collect", "collect", ("build",)),
            _t("report", "release_report", ("collect",)),
        ),
        description="Delivery Platform: release identity, sandbox build, verified artifact and provenance",
    )


def deployment_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        DEPLOYMENT,
        1,
        (
            _t("plan", "deploy_plan", ()),
            _t("approval", "deploy_approval", ("plan",), total=30 * 24 * 3600),
            _t("deploy", "deploy", ("approval",), attempts=8, timeout=600),
            _t("verify", "verify", ("deploy",), attempts=5),
            _t("report", "deploy_report", ("verify",)),
        ),
        description="Delivery Platform: authorized deployment of a verified artifact, health verification",
    )


# ── state machine ────────────────────────────────────────────────────────────


class StaleState(Exception):
    pass


def transition(
    session: Session,
    case_id: str,
    target: str,
    *,
    actor: str,
    reason: str,
    details: dict[str, Any] | None = None,
    expected: str | tuple[str, ...] | None = None,
    run_id: str | None = None,
    task_id: str | None = None,
    **changes: Any,
) -> DeliveryCase:
    """Compare-and-set state change, recorded, emitted and audited. Raises StaleState/IllegalTransition."""
    case = session.get(DeliveryCase, case_id, populate_existing=True)
    assert case is not None
    allowed = (expected,) if isinstance(expected, str) else expected
    if allowed is not None and case.state not in allowed:
        raise StaleState(f"case is {case.state}, expected {allowed}")
    check_transition(case.state, target)
    before, version = case.state, case.state_version
    result = session.execute(
        update(DeliveryCase)
        .where(DeliveryCase.id == case_id, DeliveryCase.state == before, DeliveryCase.state_version == version)
        .values(state=target, state_version=version + 1, updated_at=_now(), **changes)
    )
    if result.rowcount != 1:
        raise StaleState("the case changed concurrently")
    seq = (
        session.execute(select(func.max(DeliveryEvent.seq)).where(DeliveryEvent.case_id == case_id)).scalar() or 0
    ) + 1
    session.add(
        DeliveryEvent(
            case_id=case_id,
            project_id=case.project_id,
            seq=seq,
            from_state=before,
            to_state=target,
            actor=actor[:80],
            reason=reason[:500],
            details=details or {},
            created_at=_now(),
        )
    )
    audit.record(
        session,
        action=f"delivery.case.{target.lower()}",
        resource_type="delivery_case",
        resource_id=case_id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        user_id=actor[5:] if actor.startswith("user:") else None,
        metadata={"from": before, "to": target, "reason": reason[:300], "stage": changes.get("stage", case.stage)},
    )
    if run_id:
        boom.emit(
            session,
            run_id,
            "DELIVERY_STATE_CHANGED",
            actor=actor,
            task_id=task_id,
            payload={"case_id": case_id, "from": before, "to": target, "reason": reason[:300]},
        )
    session.flush()
    session.expire(case)
    refreshed = session.get(DeliveryCase, case_id, populate_existing=True)
    assert refreshed is not None
    return refreshed


def _completion(target: str) -> dict[str, Any]:
    return {"completed_at": _now()} if target in ("FAILED", "REJECTED", "CANCELLED", "SUCCEEDED", "ROLLED_BACK") else {}


def effective_policy(db: Session, project_id: str) -> tuple[dict[str, Any], str]:
    rec = db.execute(
        select(DeliveryPolicyRecord)
        .where(DeliveryPolicyRecord.project_id == project_id)
        .order_by(DeliveryPolicyRecord.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    pol = dpolicy.parse(rec.document if rec else None)
    return pol.view(), f"project-{rec.version}" if rec else pol.version


def invalidate_approvals(session: Session, case_id: str, stage: str, reason: str) -> int:
    n = 0
    for a in session.execute(
        select(DeliveryApproval).where(
            DeliveryApproval.case_id == case_id,
            DeliveryApproval.stage == stage,
            DeliveryApproval.invalidated_at.is_(None),
        )
    ).scalars():
        a.invalidated_at, a.invalidation_reason = _now(), reason[:300]
        n += 1
    session.flush()
    return n


def valid_approval(
    session: Session, case_id: str, stage: str, subject_sha256: str, subject_id: str | None = None
) -> DeliveryApproval | None:
    stmt = select(DeliveryApproval).where(
        DeliveryApproval.case_id == case_id,
        DeliveryApproval.stage == stage,
        DeliveryApproval.decision == "approved",
        DeliveryApproval.subject_sha256 == subject_sha256,
        DeliveryApproval.invalidated_at.is_(None),
    )
    if subject_id is not None:
        stmt = stmt.where(DeliveryApproval.subject_id == subject_id)
    return session.execute(stmt.order_by(DeliveryApproval.created_at.desc()).limit(1)).scalar_one_or_none()


# ── facts (read-only) ────────────────────────────────────────────────────────


def quality_facts(db: Session, q: QualityRun) -> dict[str, Any]:
    gate = db.execute(
        select(QualityGateDecision)
        .where(QualityGateDecision.quality_run_id == q.id)
        .order_by(QualityGateDecision.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return {
        "id": q.id,
        "status": q.status,
        "profile_id": q.profile_id,
        "revision_sha256": q.revision_sha256,
        "snapshot_id": q.snapshot_id,
        "gate_outcome": gate.outcome if gate else q.gate_outcome,
        "gate_decision_id": gate.id if gate else None,
        "input_kind": q.input_kind,
    }


def source_manifest(db: Session, q: QualityRun) -> tuple[dict[str, str] | None, str | None, str | None]:
    """(path -> sha256, manifest artifact id, problem) of exactly the revision Quality Guardian verified."""
    ev = (
        db.execute(
            select(QualityEvidence).where(
                QualityEvidence.quality_run_id == q.id, QualityEvidence.kind == "input_manifest"
            )
        )
        .scalars()
        .first()
    )
    if ev is not None and ev.artifact_id:
        row = artifacts.get_for_project(db, q.project_id, ev.artifact_id)
        if row is None:
            return None, None, "The quality run's input manifest is missing."
        try:
            doc = json.loads(artifacts.read(db, row).data)
        except artifacts.ArtifactIntegrityError:
            return None, None, "The quality run's input manifest failed integrity verification."
        files = {str(p): str(s) for p, s, _ in doc.get("files", [])}
        if workspaces.revision_hash(sorted(files.items())) != q.revision_sha256:
            return None, None, "The input manifest does not reproduce the verified revision."
        return files, row.id, None
    return None, None, "The quality run has no recorded input manifest (re-run Quality Guardian)."


def snapshot_files(db: Session, snapshot_id: str) -> dict[str, str]:
    return {
        r.path: r.sha256
        for r in db.execute(
            select(SnapshotFile).where(SnapshotFile.snapshot_id == snapshot_id, SnapshotFile.sha256.is_not(None))
        ).scalars()
        if r.sha256
    }


def recovery_facts(db: Session, project_id: str, recovery_case_id: str | None) -> dict[str, Any] | None:
    if not recovery_case_id:
        return None
    rc = db.get(RecoveryCase, recovery_case_id)
    if rc is None or rc.project_id != project_id:
        return {"id": recovery_case_id, "state": "NOT_FOUND"}
    a = db.execute(
        select(RecoveryAttempt)
        .where(RecoveryAttempt.case_id == rc.id)
        .order_by(RecoveryAttempt.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    appr = db.get(RecoveryApproval, a.approval_id) if a else None
    return {
        "id": rc.id,
        "state": rc.state,
        "outcome": rc.outcome,
        "attempt_id": a.id if a else None,
        "verification_quality_run_id": a.verification_quality_run_id if a else None,
        "repaired_revision_sha256": a.repaired_revision_sha256 if a else None,
        "approval_id": appr.id if appr else None,
        "approval_valid": bool(appr and appr.decision == "approved" and appr.invalidated_at is None),
    }


def repo_dict(r: DeliveryRepository) -> dict[str, Any]:
    return {
        "id": r.id,
        "provider": r.provider,
        "full_name": r.full_name,
        "default_branch": r.default_branch,
        "private": r.private,
        "status": r.status,
    }


def _repo(db: Session, case: DeliveryCase) -> DeliveryRepository:
    r = db.get(DeliveryRepository, case.repository_id)
    if r is None or r.project_id != case.project_id:
        raise DeliveryError("REPOSITORY_NOT_FOUND", "The repository connection is missing.", 404)
    return r


def provider_for(r: DeliveryRepository) -> Any:
    return repository_provider(r.provider, r.credential_ref, repository=r.name)


# ── creation ─────────────────────────────────────────────────────────────────


def connect_repository(
    db: Session, *, project_id: str, organization_id: str, actor_id: str, req: Any
) -> DeliveryRepository:
    from src.delivery.fakes import FakeRepositoryProvider

    if req.provider == "fake" and not get_settings().delivery_fake_providers:
        raise DeliveryError("PROVIDER_UNAVAILABLE", "Fake providers are disabled in this environment.", 422)
    if req.seed_snapshot_id and req.provider != "fake":
        raise DeliveryError("SEED_NOT_ALLOWED", "Only the fake provider can be seeded from a snapshot.", 422)
    if req.credential_ref and req.credential_ref.startswith(("ghp_", "github_pat_", "gho_", "ghs_")):
        raise DeliveryError("TOKEN_NOT_ALLOWED", "Provide a credential reference, never a token value.", 422)
    if req.seed_snapshot_id:
        fake = FakeRepositoryProvider()
        if not fake.exists(req.owner, req.name):
            snap_files = snapshot_files(db, req.seed_snapshot_id)
            blobs = BlobStore(organization_id, project_id)
            fake.seed(req.owner, req.name, {p: blobs.get(s, MAX_BLOB) for p, s in snap_files.items()})
    try:
        info = repository_provider(req.provider, req.credential_ref, repository=req.name).repository(
            req.owner, req.name
        )
    except ProviderError as exc:
        raise DeliveryError(exc.code, exc.message, 502 if exc.retryable else 409) from None
    if info.private and not req.credential_ref:
        raise DeliveryError("CREDENTIAL_REQUIRED", "Private repositories need a credential reference.", 422)
    full = info.full_name
    existing = db.execute(
        select(DeliveryRepository).where(
            DeliveryRepository.project_id == project_id,
            DeliveryRepository.provider == req.provider,
            DeliveryRepository.full_name == full,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise DeliveryError("REPOSITORY_EXISTS", "This repository is already connected to the project.")
    row = DeliveryRepository(
        organization_id=organization_id,
        project_id=project_id,
        provider=req.provider,
        owner=req.owner,
        name=req.name,
        full_name=full,
        default_branch=info.default_branch,
        private=info.private,
        provider_repository_id=info.provider_id,
        credential_ref=req.credential_ref,
        status="active",
        created_by=actor_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        action="delivery.repository.connected",
        resource_type="delivery_repository",
        resource_id=row.id,
        organization_id=organization_id,
        project_id=project_id,
        user_id=actor_id,
        metadata={
            "provider": req.provider,
            "full_name": full,
            "private": info.private,
            "credential_ref_set": bool(req.credential_ref),
        },
    )
    return row


def create_case(
    db: Session, registry: Any, *, project_id: str, organization_id: str, actor_id: str, req: Any, is_admin: bool
) -> DeliveryCase:
    q = db.get(QualityRun, req.quality_run_id)
    if q is None or q.project_id != project_id or q.organization_id != organization_id:
        raise DeliveryError("QUALITY_RUN_NOT_FOUND", "Quality run not found in this project.", 404)
    repo = db.get(DeliveryRepository, req.repository_id)
    if repo is None or repo.project_id != project_id:
        raise DeliveryError("REPOSITORY_NOT_FOUND", "Repository connection not found in this project.", 404)
    if req.recovery_case_id:
        rc = db.get(RecoveryCase, req.recovery_case_id)
        if rc is None or rc.project_id != project_id:
            raise DeliveryError("RECOVERY_CASE_NOT_FOUND", "Recovery case not found in this project.", 404)
    if req.gate_waiver_reason and not is_admin:
        raise DeliveryError("WAIVER_REQUIRES_ADMIN", "Only an owner/admin can request a quality gate waiver.", 403)
    pol, version = effective_policy(db, project_id)
    if req.gate_waiver_reason and not pol["allow_gate_waiver"]:
        raise DeliveryError("WAIVER_NOT_ALLOWED", "The delivery policy does not allow quality gate waivers.", 422)
    case = DeliveryCase(
        organization_id=organization_id,
        project_id=project_id,
        state="CREATED",
        state_version=0,
        stage="repository",
        quality_run_id=q.id,
        recovery_case_id=req.recovery_case_id,
        snapshot_id=q.snapshot_id,
        revision_sha256=q.revision_sha256,
        repository_id=repo.id,
        branch="pending",
        branch_mode=req.branch_mode,
        commit_message="pending",
        changeset={},
        eligibility={},
        policy=pol,
        policy_version=version,
        waiver={
            "requested_reason": req.gate_waiver_reason,
            "requested_by": actor_id,
            "requested_at": _now().isoformat(),
        }
        if req.gate_waiver_reason
        else {},
        created_by=actor_id,
    )
    db.add(case)
    db.flush()
    case.branch = req.branch or f"buildsphere/delivery-{case.id[:8]}"
    subject = req.commit_message or f"BuildSphere delivery of verified revision {q.revision_sha256[:12]}"
    case.commit_message = (
        f"{subject.strip()}\n\n{COMMIT_TRAILER}: {case.id}\nBuildSphere-Revision: "
        f"{q.revision_sha256}\nBuildSphere-Quality-Run: {q.id}\n"
    )
    db.add(
        DeliveryEvent(
            case_id=case.id,
            project_id=project_id,
            seq=1,
            from_state=None,
            to_state="CREATED",
            actor=f"user:{actor_id}",
            reason="delivery case created",
            details={"quality_run_id": q.id, "repository": repo.full_name, "branch": case.branch},
            created_at=_now(),
        )
    )
    audit.record(
        db,
        action="delivery.case.created",
        resource_type="delivery_case",
        resource_id=case.id,
        organization_id=organization_id,
        project_id=project_id,
        user_id=actor_id,
        metadata={
            "quality_run_id": q.id,
            "repository": repo.full_name,
            "branch": case.branch,
            "gate_waiver_requested": bool(req.gate_waiver_reason),
        },
    )
    if req.gate_waiver_reason:
        audit.record(
            db,
            action="delivery.gate_waiver.requested",
            resource_type="delivery_case",
            resource_id=case.id,
            organization_id=organization_id,
            project_id=project_id,
            user_id=actor_id,
            metadata={"reason": req.gate_waiver_reason[:500], "policy_version": version},
        )
    start_validation(db, registry, case, actor_id)
    return case


def start_validation(db: Session, registry: Any, case: DeliveryCase, actor_id: str | None) -> WorkflowRun:
    # Every validation evaluates the CURRENT policy (recorded on the case), so a re-validation sees policy changes.
    case.policy, case.policy_version = effective_policy(db, case.project_id)
    run, _ = boom.create_run(
        db,
        registry,
        project_id=case.project_id,
        organization_id=case.organization_id,
        workflow_type=REPOSITORY,
        version=1,
        run_input={"case_id": case.id},
        actor_id=actor_id,
        idempotency_key=f"delivery-validate:{case.id}:{case.state_version}",
    )
    case.validation_run_id = run.id
    db.commit()
    return run


# ── handlers ─────────────────────────────────────────────────────────────────


class _Handler:
    version = 1
    mode: Literal["worker", "gate"] = "worker"
    task_type = ""

    def __init__(self, session_factory: Callable[[], Session], registry: Any):
        self.session_factory, self.registry = session_factory, registry

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:  # pragma: no cover
        raise NotImplementedError

    def _case(self, ctx: TaskContext) -> DeliveryCase:
        case = ctx.db.get(DeliveryCase, str(ctx.run_input.get("case_id", "")), populate_existing=True)
        if case is None or case.project_id != ctx.project_id or case.organization_id != ctx.organization_id:
            raise TaskFailure("CASE_NOT_FOUND", "The delivery case is missing.", retryable=False)
        return case

    def _write(self, ctx: TaskContext, fn: Callable[[Session], Any]) -> Any:
        return _fenced(ctx, self.session_factory, fn)

    def _move(
        self,
        ctx: TaskContext,
        case_id: str,
        target: str,
        reason: str,
        *,
        details: dict[str, Any] | None = None,
        expected: str | tuple[str, ...] | None = None,
        extra: Callable[[Session], Any] | None = None,
        **changes: Any,
    ) -> None:
        def write(session: Session) -> None:
            if extra is not None:
                extra(session)
            transition(
                session,
                case_id,
                target,
                actor="delivery",
                reason=reason,
                details=details,
                expected=expected,
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                **changes,
            )

        try:
            self._write(ctx, write)
        except StaleState:
            raise TaskCancelled() from None

    def _halt(
        self,
        ctx: TaskContext,
        case_id: str,
        target: str,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        extra: Callable[[Session], Any] | None = None,
    ) -> TaskOutcome:
        self._move(
            ctx,
            case_id,
            target,
            message,
            details={"code": code, **(details or {})},
            extra=extra,
            failure_code=code,
            failure_message=message[:2000],
            outcome=target,
            **_completion(target),
        )
        return TaskOutcome.succeeded(halted=True, state=target, code=code)

    def _provider_failure(
        self, ctx: TaskContext, case_id: str, exc: ProviderError, extra: Callable[[Session], Any] | None = None
    ) -> TaskOutcome:
        if exc.retryable and ctx.attempt_number < 3:
            raise TaskFailure(exc.code, exc.message, retryable=True)
        return self._halt(ctx, case_id, "FAILED", exc.code, exc.message, extra=extra)

    def _artifact(
        self,
        session: Session,
        ctx: TaskContext,
        case: DeliveryCase,
        kind: str,
        name: str,
        doc: Any,
        media: str = "application/json",
        meta: dict[str, Any] | None = None,
    ) -> Any:
        data = doc if isinstance(doc, bytes) else canonical_bytes(doc)
        return artifacts.register(
            session,
            organization_id=case.organization_id,
            project_id=case.project_id,
            artifact_type=kind,
            name=name,
            data=data,
            media_type=media,
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            attempt_number=ctx.attempt_number,
            metadata={"case_id": case.id, "delivery_version": DELIVERY_VERSION, **(meta or {})},
            created_by=case.created_by,
        )

    def _link(self, ctx: TaskContext) -> DeliveryLink | None:
        return ctx.db.execute(
            select(DeliveryLink).where(DeliveryLink.run_id == ctx.run_id, DeliveryLink.task_key == ctx.task_key)
        ).scalar_one_or_none()

    def _record_link(self, ctx: TaskContext, case: DeliveryCase, kind: str, child_id: str, child_run_id: str) -> None:
        def write(session: Session) -> None:
            if session.execute(
                select(DeliveryLink.id).where(DeliveryLink.run_id == ctx.run_id, DeliveryLink.task_key == ctx.task_key)
            ).first():
                return
            session.add(
                DeliveryLink(
                    case_id=case.id,
                    project_id=case.project_id,
                    run_id=ctx.run_id,
                    task_key=ctx.task_key,
                    child_kind=kind,
                    child_id=child_id,
                    child_run_id=child_run_id,
                    created_at=_now(),
                )
            )
            boom.emit(
                session,
                ctx.run_id,
                "DELIVERY_CHILD_STARTED",
                actor="delivery",
                task_id=ctx.task_id,
                payload={"case_id": case.id, "kind": kind, "child_id": child_id, "child_run_id": child_run_id},
            )

        self._write(ctx, write)

    def _wait_child(self, child_run_id: str) -> None:
        db = self.session_factory()
        try:
            done = _child_settled(db, child_run_id)
        finally:
            db.close()
        if not done:
            raise TaskSuspended("waiting for a child run", lambda s: not _child_settled(s, child_run_id))


def _child_settled(db: Session, child_run_id: str) -> bool:
    run = db.get(WorkflowRun, child_run_id, populate_existing=True)
    if run is None or run.status in states.RUN_TERMINAL:
        return True
    job = db.execute(select(SandboxJob).where(SandboxJob.run_id == child_run_id)).scalar_one_or_none()
    return job is not None and job.status in TERMINAL_JOB_STATES and run.status != states.RUN_RUNNING


def _case_state(db: Session, case_id: str) -> str | None:
    row = db.execute(select(DeliveryCase.state).where(DeliveryCase.id == case_id)).first()
    return row[0] if row else None


# repository_delivery@1 ───────────────────────────────────────────────────────


class ValidateHandler(_Handler):
    task_type = "delivery.validate"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state not in (
            "CREATED",
            "READY",
            "REJECTED",
            "NEEDS_HUMAN_REVIEW",
            "AWAITING_APPROVAL",
            "APPROVED",
            "VALIDATING",
        ):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        if case.state != "VALIDATING":

            def reset(session: Session) -> None:
                invalidate_approvals(session, case.id, "repository", "re-validation started")

            self._move(
                ctx,
                case.id,
                "VALIDATING",
                "eligibility and change-set validation started",
                extra=reset,
                failure_code=None,
                failure_message=None,
                outcome=None,
                stage="repository",
            )
            case = self._case(ctx)
        db = ctx.db
        q = db.get(QualityRun, case.quality_run_id)
        if q is None:
            ctx.db.rollback()
            return self._halt(ctx, case.id, "REJECTED", "QUALITY_RUN_NOT_FOUND", "The quality run is missing.")
        quality = quality_facts(db, q)
        source, manifest_id, manifest_problem = source_manifest(db, q)
        base = snapshot_files(db, case.snapshot_id)
        recovery = recovery_facts(db, case.project_id, case.recovery_case_id)
        repo = _repo(db, case)
        repo_info = repo_dict(repo)
        pol, version = case.policy, case.policy_version
        waiver_reason = (case.waiver or {}).get("requested_reason")
        ctx.db.rollback()
        try:
            provider = provider_for(repo)
            current = provider.branch(repo.owner, repo.name, case.branch)
            base_branch = (
                current
                if case.branch_mode == "existing"
                else provider.branch(repo.owner, repo.name, repo_info["default_branch"])
            )
        except ProviderError as exc:
            return self._provider_failure(ctx, case.id, exc)
        verdict = eligibility.evaluate(
            quality=quality,
            manifest_ok=source is not None,
            manifest_problem=manifest_problem,
            recovery=recovery,
            policy=pol,
            repository=repo_info,
            branch=case.branch,
            branch_mode=case.branch_mode,
            branch_info={"sha": current.sha, "protected": current.protected} if current else None,
            waiver_reason=waiver_reason,
        )
        if not verdict["eligible"] or source is None:
            return self._halt(
                ctx,
                case.id,
                "REJECTED",
                verdict["problems"][0]["code"] if verdict["problems"] else "SOURCE_REVISION_INVALID",
                "Delivery is not eligible: " + "; ".join(p["message"] for p in verdict["problems"])[:1500],
                details={"problems": verdict["problems"]},
                extra=lambda s: _set(s, case.id, eligibility=verdict),
            )
        if base_branch is None:
            return self._halt(ctx, case.id, "FAILED", "BASE_BRANCH_NOT_FOUND", "The base branch does not exist.")
        try:
            tree = provider.tree(repo.owner, repo.name, base_branch.sha)
        except ProviderError as exc:
            return self._provider_failure(ctx, case.id, exc)
        blobs = BlobStore(case.organization_id, case.project_id)
        try:
            doc = changesets.compute(
                source=source,
                base=base,
                read=lambda sha: blobs.get(sha, MAX_BLOB),
                target_tree=tree,
                policy=pol,
                identity={
                    "case_id": case.id,
                    "revision_sha256": case.revision_sha256,
                    "repository": repo_info["full_name"],
                    "provider": repo_info["provider"],
                    "branch": case.branch,
                    "branch_mode": case.branch_mode,
                    "base_branch": base_branch.name,
                    "target_head_sha": base_branch.sha,
                    "commit_message": case.commit_message,
                },
            )
        except (ImportFailure, OSError, ValueError) as exc:
            return self._halt(
                ctx,
                case.id,
                "FAILED",
                "SOURCE_INTEGRITY_FAILED",
                f"Source content could not be read and verified: {exc}"[:500],
            )
        summary = {k: v for k, v in doc.items() if k != "diffs"}
        waiver = dict(case.waiver or {})
        if verdict["waiver_used"]:
            waiver.update(
                {
                    "used": True,
                    "gate_outcome": quality["gate_outcome"],
                    "reason": waiver_reason,
                    "policy_version": version,
                    "applied_at": _now().isoformat(),
                }
            )

        def store(session: Session) -> None:
            fresh = session.get(DeliveryCase, case.id, populate_existing=True)
            assert fresh is not None
            art = self._artifact(
                session,
                ctx,
                fresh,
                "delivery_changeset",
                f"delivery-changeset-{case.id[:8]}.json",
                doc,
                meta={"changeset_sha256": doc["changeset_sha256"]},
            )
            fresh.changeset = {**summary, "artifact_id": art.id}
            fresh.changeset_sha256 = doc["changeset_sha256"]
            fresh.base_head_sha = base_branch.sha
            fresh.eligibility = verdict
            fresh.waiver = waiver
            fresh.gate_decision_id = quality["gate_decision_id"]
            fresh.manifest_artifact_id = manifest_id
            if verdict["waiver_used"]:
                audit.record(
                    session,
                    action="delivery.gate_waiver.applied",
                    resource_type="delivery_case",
                    resource_id=case.id,
                    organization_id=case.organization_id,
                    project_id=case.project_id,
                    user_id=(case.waiver or {}).get("requested_by"),
                    metadata={"gate_outcome": quality["gate_outcome"], "policy_version": version},
                )

        self._write(ctx, store)
        if doc["conflicts"]:
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "CONFLICTS_DETECTED",
                f"{len(doc['conflicts'])} path(s) changed in the target since the snapshot; nothing was written.",
                details={"conflicts": doc["conflicts"][:20]},
            )
        if doc["problems"]:
            p = doc["problems"][0]
            return self._halt(
                ctx,
                case.id,
                "REJECTED",
                p["code"],
                "The change set cannot be delivered: "
                + "; ".join(f"{x['path']}: {x['message']}" for x in doc["problems"][:10])[:1500],
                details={"problems": doc["problems"][:50]},
            )
        self._move(
            ctx,
            case.id,
            "READY",
            "eligible; change set computed against the target head",
            details={"changeset_sha256": doc["changeset_sha256"], "summary": doc["summary"]},
        )
        self._move(
            ctx,
            case.id,
            "AWAITING_APPROVAL",
            "waiting for an owner/admin to approve the exact change set",
            details={"changeset_sha256": doc["changeset_sha256"]},
            expected="READY",
        )
        return TaskOutcome.succeeded(changeset_sha256=doc["changeset_sha256"], summary=doc["summary"])


def _set(session: Session, case_id: str, **values: Any) -> None:
    session.execute(update(DeliveryCase).where(DeliveryCase.id == case_id).values(**values))


class RepositoryApprovalHandler(_Handler):
    task_type = "delivery.repository_approval"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        state = case.state
        ctx.db.rollback()
        if state == "AWAITING_APPROVAL":
            raise TaskSuspended(
                "waiting for the change-set approval", lambda s: _case_state(s, case.id) == "AWAITING_APPROVAL"
            )
        if state == "APPROVED":
            return TaskOutcome.succeeded(approved=True)
        return TaskOutcome.succeeded(halted=True, state=state)


def _changes(case: DeliveryCase) -> list[FileChange]:
    blobs = BlobStore(case.organization_id, case.project_id)
    out = []
    for f in case.changeset.get("files", []):
        if f["status"] != "pending":
            continue
        if f["op"] == "delete":
            out.append(FileChange(f["path"], None))
            continue
        data = blobs.get(f["new_sha256"], MAX_BLOB)
        from src.delivery.providers import git_blob_sha

        if git_blob_sha(data) != f["new_git_sha"]:
            raise ImportFailure("SOURCE_INTEGRITY_FAILED", f"{f['path']} does not match the approved content.")
        out.append(FileChange(f["path"], data))
    return out


class ApplyHandler(_Handler):
    """APPROVED -> PREPARING -> REPOSITORY_UPDATED: re-verifies the approval, gate and target head; stages content."""

    task_type = "delivery.apply"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state not in ("APPROVED", "PREPARING"):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        db = ctx.db
        approval = valid_approval(db, case.id, "repository", case.changeset_sha256 or "")
        stored = dict(case.changeset)
        recomputed = changesets.changeset_hash(stored) if stored else None
        q = db.get(QualityRun, case.quality_run_id)
        quality = quality_facts(db, q) if q else None
        repo = _repo(db, case)
        ctx.db.rollback()
        if approval is None or recomputed != case.changeset_sha256:
            return self._halt(
                ctx,
                case.id,
                "FAILED",
                "APPROVAL_INVALID",
                "No valid approval for this exact change set (or the stored change set no longer matches its hash).",
            )
        if case.state == "APPROVED":
            self._move(
                ctx,
                case.id,
                "PREPARING",
                "re-verifying the gate, the approval and the target head",
                details={"approval_id": approval.id},
            )
        gate_ok = quality is not None and (quality["gate_outcome"] == "PASS" or (case.waiver or {}).get("used"))
        if not gate_ok or (quality and quality["gate_decision_id"] != case.gate_decision_id):
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "QUALITY_GATE_CHANGED",
                "The quality gate decision changed after approval; re-validate.",
                extra=lambda s: invalidate_approvals(s, case.id, "repository", "quality gate changed"),
            )
        try:
            provider = provider_for(repo)
            head_branch = case.branch if case.branch_mode == "existing" else case.changeset.get("base_branch")
            head = provider.branch(repo.owner, repo.name, str(head_branch))
            target_exists = provider.branch(repo.owner, repo.name, case.branch)
        except ProviderError as exc:
            return self._provider_failure(ctx, case.id, exc)
        if head is None or head.sha != case.base_head_sha:
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "STALE_TARGET",
                "The target branch moved after approval; nothing was written. Re-validate.",
                details={"approved_head": case.base_head_sha, "current_head": head.sha if head else None},
                extra=lambda s: invalidate_approvals(s, case.id, "repository", "target head moved"),
            )
        if case.branch_mode == "new" and target_exists is not None and not case.commit_sha:
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "BRANCH_EXISTS",
                f"Branch {case.branch} was created by someone else after approval.",
                extra=lambda s: invalidate_approvals(s, case.id, "repository", "branch appeared"),
            )
        try:
            changes = _changes(case)
        except (ImportFailure, OSError, ValueError) as exc:
            return self._halt(ctx, case.id, "FAILED", "SOURCE_INTEGRITY_FAILED", str(exc)[:500])
        self._move(
            ctx,
            case.id,
            "REPOSITORY_UPDATED",
            "change set staged on the approved target head; every content hash re-verified",
            details={"files": len(changes), "head": case.base_head_sha},
            expected="PREPARING",
        )
        return TaskOutcome.succeeded(files=len(changes))


class CommitHandler(_Handler):
    """REPOSITORY_UPDATED -> COMMITTED: creates the commit and verifies it object by object."""

    task_type = "delivery.commit"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state != "REPOSITORY_UPDATED":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        repo = _repo(ctx.db, case)
        ctx.db.rollback()
        try:
            changes = _changes(case)
        except (ImportFailure, OSError, ValueError) as exc:
            return self._halt(ctx, case.id, "FAILED", "SOURCE_INTEGRITY_FAILED", str(exc)[:500])
        try:
            provider = provider_for(repo)
            commit = provider.create_commit(
                repo.owner, repo.name, base_commit=str(case.base_head_sha), changes=changes, message=case.commit_message
            )
            head_tree = provider.tree(repo.owner, repo.name, str(case.base_head_sha))
            new_tree = provider.tree(repo.owner, repo.name, commit.sha)
            info = provider.commit(repo.owner, repo.name, commit.sha)
        except ProviderError as exc:
            return self._provider_failure(ctx, case.id, exc)
        problems = verify_commit(case, info.parents, head_tree, new_tree)
        if problems:
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "COMMIT_VERIFICATION_FAILED",
                "The created commit does not match the approved change set (it was not pushed): "
                + "; ".join(problems[:5]),
                details={"commit_sha": commit.sha, "problems": problems[:20]},
            )
        self._move(
            ctx,
            case.id,
            "COMMITTED",
            "commit created and verified (parent, every path, nothing else)",
            details={"commit_sha": commit.sha},
            commit_sha=commit.sha,
            expected="REPOSITORY_UPDATED",
        )
        return TaskOutcome.succeeded(commit_sha=commit.sha)


def verify_commit(
    case: DeliveryCase, parents: tuple[str, ...], head_tree: dict[str, Any], new_tree: dict[str, Any]
) -> list[str]:
    problems = []
    if tuple(parents) != (case.base_head_sha,):
        problems.append(f"unexpected parents {list(parents)}")
    expected = {f["path"]: f for f in case.changeset.get("files", []) if f["status"] == "pending"}
    old_ids = {p: e.sha for p, e in head_tree.items()}
    new_ids = {p: e.sha for p, e in new_tree.items()}
    changed = {p for p in set(old_ids) | set(new_ids) if old_ids.get(p) != new_ids.get(p)}
    for extra in sorted(changed - set(expected)):
        problems.append(f"{extra} changed but is not in the change set")
    for path, f in expected.items():
        entry = new_tree.get(path)
        if f["op"] == "delete":
            if entry is not None:
                problems.append(f"{path} was not deleted")
        elif entry is None or entry.sha != f["new_git_sha"]:
            problems.append(f"{path} does not have the approved content")
    return problems


class PushHandler(_Handler):
    """COMMITTED -> PUSHED: creates the delivery branch or fast-forwards it; verifies the remote head."""

    task_type = "delivery.push"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state != "COMMITTED":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        repo = _repo(ctx.db, case)
        ctx.db.rollback()
        try:
            provider = provider_for(repo)
            current = provider.branch(repo.owner, repo.name, case.branch)
            if current is not None and current.sha == case.commit_sha:
                pass  # idempotent: an earlier attempt already pushed exactly this commit
            elif case.branch_mode == "new":
                if current is not None:
                    return self._halt(
                        ctx,
                        case.id,
                        "NEEDS_HUMAN_REVIEW",
                        "BRANCH_EXISTS",
                        f"Branch {case.branch} appeared before the push; nothing was overwritten.",
                    )
                provider.create_branch(repo.owner, repo.name, case.branch, str(case.commit_sha))
            else:
                provider.update_branch(
                    repo.owner, repo.name, case.branch, str(case.commit_sha), expected_sha=str(case.base_head_sha)
                )
            after = provider.branch(repo.owner, repo.name, case.branch)
        except ProviderError as exc:
            if exc.code in ("STALE_BRANCH", "NOT_FAST_FORWARD", "BRANCH_EXISTS", "REJECTED", "NOT_AUTHORIZED"):
                return self._halt(
                    ctx,
                    case.id,
                    "FAILED",
                    "PUSH_REJECTED",
                    f"The provider rejected the push ({exc.code}); nothing was forced.",
                    details={"provider_code": exc.code},
                )
            return self._provider_failure(ctx, case.id, exc)
        if after is None or after.sha != case.commit_sha:
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "PUSH_NOT_VERIFIED",
                "The branch head does not point at the delivered commit.",
                details={"branch_head": after.sha if after else None},
            )
        self._move(
            ctx,
            case.id,
            "PUSHED",
            f"{case.branch} now points at the verified commit",
            details={"commit_sha": case.commit_sha, "branch": case.branch},
            pushed_at=_now(),
            expected="COMMITTED",
            stage="release",
        )
        return TaskOutcome.succeeded(commit_sha=case.commit_sha, branch=case.branch)


class _ReportHandler(_Handler):
    kind = ""

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        ctx.db.rollback()
        ids = self._write(ctx, lambda s: store_report(s, case.id, self.kind, run_id=ctx.run_id, task_id=ctx.task_id))
        return TaskOutcome.succeeded(report_ids=ids, state=case.state)


class RepositoryReportHandler(_ReportHandler):
    task_type = "delivery.repository_report"
    kind = "repository"


# release_workflow@1 ───────────────────────────────────────────────────────────


def _release_of(ctx: TaskContext) -> DeliveryRelease:
    r = ctx.db.get(DeliveryRelease, str(ctx.run_input.get("release_id", "")), populate_existing=True)
    if r is None or r.project_id != ctx.project_id:
        raise TaskFailure("RELEASE_NOT_FOUND", "The release is missing.", retryable=False)
    return r


def _release_set(session: Session, release_id: str, **values: Any) -> None:
    session.execute(update(DeliveryRelease).where(DeliveryRelease.id == release_id).values(updated_at=_now(), **values))


def _release_failed(release_id: str, code: str) -> Callable[[Session], None]:
    def write(session: Session) -> None:
        _release_set(session, release_id, state="failed", failure_code=code)

    return write


def _touch_ref(ref_id: str) -> Callable[[Session], None]:
    def write(session: Session) -> None:
        session.execute(
            update(DeliverySecretRef)
            .where(DeliverySecretRef.id == ref_id)
            .values(last_accessed_at=_now(), access_count=DeliverySecretRef.access_count + 1)
        )

    return write


def create_release(db: Session, registry: Any, *, case: DeliveryCase, actor_id: str, req: Any) -> DeliveryRelease:
    if case.state != "PUSHED":
        raise DeliveryError("CASE_NOT_PUSHED", f"Releases start from a pushed delivery (case is {case.state}).")
    q = db.get(QualityRun, case.quality_run_id)
    assert q is not None
    existing = {
        v for (v,) in db.execute(select(DeliveryRelease.version).where(DeliveryRelease.project_id == case.project_id))
    }
    version = release.version(case.policy, commit_sha=str(case.commit_sha), requested=req.version, existing=existing)
    identity = release.identity(case.project_id, str(case.commit_sha), case.revision_sha256)
    if db.execute(select(DeliveryRelease.id).where(DeliveryRelease.identity == identity)).first():
        raise DeliveryError("DUPLICATE_RELEASE", "A release of this exact commit and revision already exists.")
    notes = req.notes or release.notes(
        case={
            "id": case.id,
            "commit_sha": case.commit_sha,
            "revision_sha256": case.revision_sha256,
            "waiver": case.waiver if (case.waiver or {}).get("used") else None,
        },
        changeset=case.changeset,
        quality=quality_facts(db, q),
        recovery=recovery_facts(db, case.project_id, case.recovery_case_id),
    )
    r = DeliveryRelease(
        case_id=case.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        identity=identity,
        version=version,
        commit_sha=str(case.commit_sha),
        revision_sha256=case.revision_sha256,
        quality_run_id=case.quality_run_id,
        state="draft",
        notes=notes,
        provenance={},
        created_by=actor_id,
    )
    db.add(r)
    db.flush()
    run, _ = boom.create_run(
        db,
        registry,
        project_id=case.project_id,
        organization_id=case.organization_id,
        workflow_type=RELEASE,
        version=1,
        run_input={"case_id": case.id, "release_id": r.id},
        actor_id=actor_id,
        idempotency_key=f"delivery-release:{r.id}",
    )
    r.build_run_id = run.id
    case.current_release_id = r.id
    audit.record(
        db,
        action="delivery.release.created",
        resource_type="delivery_release",
        resource_id=r.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        user_id=actor_id,
        metadata={"version": version, "identity": identity, "commit_sha": case.commit_sha},
    )
    db.commit()
    return r


class ReleasePrepareHandler(_Handler):
    task_type = "delivery.release_prepare"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, r = self._case(ctx), _release_of(ctx)
        if case.state not in ("PUSHED", "RELEASE_PREPARED"):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        repo = _repo(ctx.db, case)
        q = ctx.db.get(QualityRun, case.quality_run_id)
        assert q is not None
        ctx.db.rollback()
        try:
            provider_for(repo).commit(repo.owner, repo.name, r.commit_sha)
        except ProviderError as exc:
            return self._provider_failure(ctx, case.id, exc, extra=_release_failed(r.id, exc.code))
        if case.state == "RELEASE_PREPARED":
            return TaskOutcome.succeeded(release_id=r.id)

        def write(session: Session) -> None:
            if not (r.provenance or {}).get("workspace_id"):
                qrow = session.get(QualityRun, q.id)
                assert qrow is not None
                ws = baseline.from_quality_run(session, qrow, case.created_by)
                _release_set(session, r.id, state="building", provenance={"workspace_id": ws.id})
            transition(
                session,
                case.id,
                "RELEASE_PREPARED",
                actor="delivery",
                reason=f"release {r.version} prepared (identity {r.identity[:12]})",
                expected="PUSHED",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                details={"release_id": r.id, "version": r.version},
            )

        try:
            self._write(ctx, write)
        except RecoveryError as exc:
            return self._halt(ctx, case.id, "FAILED", exc.code, exc.message, extra=_release_failed(r.id, exc.code))
        except StaleState:
            raise TaskCancelled() from None
        return TaskOutcome.succeeded(release_id=r.id)


class BuildHandler(_Handler):
    task_type = "delivery.build"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, r = self._case(ctx), _release_of(ctx)
        if case.state not in ("RELEASE_PREPARED", "BUILDING"):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        link = self._link(ctx)
        if link is not None:
            ctx.db.rollback()
            self._wait_child(link.child_run_id)
            return TaskOutcome.succeeded()
        s = get_settings()
        image = s.delivery_build_image if s.delivery_build_image in s.sandbox_images else "python-3.12"
        plan = builds.plan(case.policy.get("build_limits", {}), image, s.sandbox_images.get(image))
        ws_id = str((r.provenance or {}).get("workspace_id"))
        ctx.db.rollback()
        if case.state == "RELEASE_PREPARED":
            self._move(
                ctx,
                case.id,
                "BUILDING",
                "building in the Assembly Sandbox (network none)",
                details={"harness": builds.LABEL, "image": image},
                expected="RELEASE_PREPARED",
            )
        req = sandbox.ExecutionRequest(
            workspace_id=ws_id,
            workspace_revision=case.revision_sha256,
            image=image,
            command=tuple(builds.command()),
            purpose="build",
            outputs=tuple(plan["outputs"]),
            environment=(),
            limits=tuple(sorted(plan["limits"].items())),
            network="none",
        )
        db = self.session_factory()
        try:
            job, _ = create_execution(
                db,
                self.registry,
                project_id=case.project_id,
                organization_id=case.organization_id,
                req=req,
                actor_id=case.created_by,
                idempotency_key=f"delivery-build:{r.id}",
                approval_source=f"delivery:{case.id}:{(case.changeset_sha256 or '')[:16]}",
            )
            job_id, job_run = job.id, job.run_id
        except (sandbox.SandboxError, workspaces.WorkspaceError) as exc:
            db.rollback()
            return self._halt(ctx, case.id, "FAILED", exc.code, exc.message, extra=_release_failed(r.id, exc.code))
        except ValueError as exc:  # an invalid job specification (pydantic): never retried blindly
            db.rollback()
            return self._halt(
                ctx,
                case.id,
                "FAILED",
                "BUILD_SPEC_INVALID",
                str(exc)[:500],
                extra=_release_failed(r.id, "BUILD_SPEC_INVALID"),
            )
        finally:
            db.close()
        self._record_link(ctx, case, "sandbox", job_id, job_run)
        self._write(
            ctx,
            lambda s2: _release_set(
                s2, r.id, build_job_id=job_id, provenance={**(r.provenance or {}), "build_plan": plan}
            ),
        )
        self._wait_child(job_run)
        return TaskOutcome.succeeded()


class CollectHandler(_Handler):
    """BUILDING -> ARTIFACT_READY: verifies the artifact hash and every archived file against the revision."""

    task_type = "delivery.collect"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, r = self._case(ctx), _release_of(ctx)
        if case.state != "BUILDING":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        db = ctx.db
        job = db.get(SandboxJob, r.build_job_id or "")

        def fail(code: str, message: str) -> TaskOutcome:
            return self._halt(
                ctx,
                case.id,
                "FAILED",
                code,
                message,
                extra=lambda s: _release_set(s, r.id, state="failed", failure_code=code),
            )

        if job is None or job.status != "completed" or job.exit_code != 0:
            code = (job.failure_code or job.status) if job else "JOB_MISSING"
            db.rollback()
            return fail("BUILD_FAILED", f"The sandbox build did not complete ({code}).")
        outputs: dict[str, tuple[str, bytes]] = {}
        for artifact_id in job.output_artifact_ids:
            row = artifacts.get_for_project(db, case.project_id, artifact_id)
            if row is None:
                continue
            try:
                outputs[str((row.metadata_json or {}).get("path"))] = (row.id, artifacts.read(db, row).data)
            except artifacts.ArtifactIntegrityError:
                db.rollback()
                return fail("ARTIFACT_INTEGRITY_FAILED", "A build output failed integrity verification.")
        q = db.get(QualityRun, case.quality_run_id)
        assert q is not None
        source, _, problem = source_manifest(db, q)
        spec = {
            "job_id": job.id,
            "spec_sha256": job.spec_sha256,
            "image_ref": job.image_ref,
            "runtime_profile": job.runtime_profile,
            "run_id": job.run_id,
        }
        repo = repo_dict(_repo(db, case))
        db.rollback()
        try:
            rep = json.loads(outputs.get(f"{builds.OUT_DIR}/report.json", ("", b"{}"))[1])
        except ValueError:
            rep = {}
        if not rep.get("ok"):
            return fail(
                "BUILD_FAILED",
                "The build reported errors: "
                + json.dumps(
                    {"compile_errors": rep.get("compile_errors", [])[:5], "refused": rep.get("refused", [])[:5]}
                )[:800],
            )
        if builds.ARCHIVE not in outputs or source is None:
            return fail("ARTIFACT_MISSING", problem or "The build produced no archive.")
        archive_id, archive = outputs[builds.ARCHIVE]
        sha = hashlib.sha256(archive).hexdigest()
        if sha != (rep.get("artifact") or {}).get("sha256"):
            return fail("ARTIFACT_HASH_MISMATCH", "The archive hash differs from the build report.")
        if len(archive) > get_settings().delivery_max_artifact_bytes:
            return fail("ARTIFACT_TOO_LARGE", "The artifact exceeds the configured size limit.")
        try:
            members = builds.read_archive(archive)
        except ValueError as exc:
            return fail("ARTIFACT_INVALID", str(exc))
        archived = {p: hashlib.sha256(d).hexdigest() for p, d in members.items()}
        if archived != source:
            missing = sorted(set(source) - set(archived))[:5]
            extra = sorted(set(archived) - set(source))[:5]
            changed = sorted(p for p in set(source) & set(archived) if source[p] != archived[p])[:5]
            return fail(
                "ARTIFACT_CONTENT_MISMATCH",
                f"The archive differs from the verified revision (missing "
                f"{missing}, unexpected {extra}, changed {changed}).",
            )
        provenance = {
            "schema": "buildsphere.provenance/1",
            "release": {"id": r.id, "identity": r.identity, "version": r.version},
            "subject": {
                "artifact_id": archive_id,
                "sha256": sha,
                "size_bytes": len(archive),
                "kind": builds.ARTIFACT_KIND,
                "ecosystem": builds.ECOSYSTEM,
            },
            "source": {
                "revision_sha256": case.revision_sha256,
                "snapshot_id": case.snapshot_id,
                "manifest_artifact_id": case.manifest_artifact_id,
                "files": len(source),
            },
            "repository": {**repo, "branch": case.branch, "commit_sha": case.commit_sha},
            "quality": {"run_id": case.quality_run_id, "gate_decision_id": case.gate_decision_id},
            "recovery": {"case_id": case.recovery_case_id},
            "builder": {
                "harness": builds.LABEL,
                "harness_template_sha256": builds.TEMPLATE_SHA256,
                "command_sha256": builds.command_sha256(),
                "network": "none",
                **spec,
                "python": rep.get("python"),
            },
            "verification": {"archive_members_match_revision": True, "member_count": len(members)},
            "built_at": _now().isoformat(),
        }

        def write(session: Session) -> str:
            fresh = session.get(DeliveryCase, case.id)
            assert fresh is not None
            art = self._artifact(
                session,
                ctx,
                fresh,
                "delivery_provenance",
                f"provenance-{r.version}.json",
                provenance,
                meta={"release_id": r.id, "artifact_sha256": sha},
            )
            _release_set(
                session,
                r.id,
                state="ready",
                artifact_id=archive_id,
                artifact_sha256=sha,
                provenance={**(r.provenance or {}), **provenance, "provenance_artifact_id": art.id},
            )
            transition(
                session,
                case.id,
                "ARTIFACT_READY",
                actor="delivery",
                reason=f"artifact {sha[:12]} verified against the revision",
                expected="BUILDING",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                details={"release_id": r.id, "artifact_sha256": sha},
                stage="deployment",
            )
            return str(art.id)

        try:
            prov_id = self._write(ctx, write)
        except StaleState:
            raise TaskCancelled() from None
        return TaskOutcome.succeeded(artifact_sha256=sha, provenance_artifact_id=prov_id)


class ReleaseReportHandler(_ReportHandler):
    task_type = "delivery.release_report"
    kind = "release"


# deployment_workflow@1 ────────────────────────────────────────────────────────

DEPLOYABLE = ("ARTIFACT_READY", "SUCCEEDED", "ROLLED_BACK", "REJECTED")


def deployable(case: DeliveryCase) -> bool:
    return case.state in DEPLOYABLE and (case.state != "REJECTED" or case.stage == "deployment")


def target_dict(t: DeliveryTarget) -> dict[str, Any]:
    return {
        "id": t.id,
        "name": t.name,
        "provider": t.provider,
        "config": t.config,
        "allowed_hosts": t.allowed_hosts,
        "health_url": t.health_url,
    }


def create_deployment(db: Session, registry: Any, *, case: DeliveryCase, actor_id: str, req: Any) -> DeliveryDeployment:
    if not deployable(case):
        raise DeliveryError(
            "CASE_NOT_DEPLOYABLE", f"Deployments start from a verified artifact (case is {case.state})."
        )
    r = db.get(DeliveryRelease, req.release_id)
    if r is None or r.case_id != case.id:
        raise DeliveryError("RELEASE_NOT_FOUND", "Release not found for this delivery case.", 404)
    if r.state not in ("ready", "approved", "published") or not r.artifact_sha256:
        raise DeliveryError("RELEASE_NOT_READY", "The release has no verified artifact.")
    env = db.get(DeliveryEnvironment, req.environment_id)
    if env is None or env.project_id != case.project_id:
        raise DeliveryError("ENVIRONMENT_NOT_FOUND", "Environment not found in this project.", 404)
    target = db.get(DeliveryTarget, env.target_id)
    if target is None or target.status != "active":
        raise DeliveryError("TARGET_NOT_AVAILABLE", "The environment's deployment target is not available.")
    pol = case.policy
    if env.name not in pol.get("allowed_environments", []):
        raise DeliveryError("ENVIRONMENT_NOT_AUTHORIZED", f"{env.name} is not in the policy's allowed environments.")
    if target.name not in pol.get("allowed_targets", []):
        raise DeliveryError("TARGET_NOT_AUTHORIZED", f"{target.name} is not in the policy's allowed targets.")
    if env.kind == "production" and r.state not in ("approved", "published"):
        raise DeliveryError("RELEASE_NOT_APPROVED", "Production deployments need an approved release.")
    busy = db.execute(
        select(DeliveryDeployment.id).where(
            DeliveryDeployment.environment_id == env.id,
            DeliveryDeployment.state.in_(
                ("planned", "awaiting_approval", "approved", "deploying", "deployed", "verifying")
            ),
        )
    ).first()
    if busy:
        raise DeliveryError("DEPLOYMENT_IN_PROGRESS", "Another deployment to this environment is in progress.")
    try:
        deployment_provider(target.provider).validate_target(target_dict(target))
    except ProviderError as exc:
        raise DeliveryError(exc.code, exc.message, 422) from None
    previous = db.execute(
        select(DeliveryDeployment)
        .where(DeliveryDeployment.environment_id == env.id, DeliveryDeployment.state == "succeeded")
        .order_by(DeliveryDeployment.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    secret_names = sorted(
        n for (n,) in db.execute(select(DeliverySecretRef.name).where(DeliverySecretRef.environment_id == env.id))
    )
    needs_approval = env.kind == "production" or env.requires_approval
    plan = {
        "schema": "buildsphere.deployment-plan/1",
        "case_id": case.id,
        "release_id": r.id,
        "release_version": r.version,
        "artifact_sha256": r.artifact_sha256,
        "commit_sha": r.commit_sha,
        "environment": {"id": env.id, "name": env.name, "kind": env.kind},
        "target": {"id": target.id, "name": target.name, "provider": target.provider},
        "secret_refs": secret_names,
        "requires_approval": needs_approval,
        "previous_deployment_id": previous.id if previous else None,
        "rollback": env.rollback,
        "timeout_seconds": pol.get("deployment_timeout_seconds", 600),
    }
    d = DeliveryDeployment(
        case_id=case.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        release_id=r.id,
        environment_id=env.id,
        target_id=target.id,
        kind="deploy",
        state="planned",
        plan=plan,
        plan_sha256=sha256_hex(plan),
        artifact_sha256=str(r.artifact_sha256),
        status_detail={},
        health={},
        previous_deployment_id=previous.id if previous else None,
        created_by=actor_id,
    )
    db.add(d)
    db.flush()
    run, _ = boom.create_run(
        db,
        registry,
        project_id=case.project_id,
        organization_id=case.organization_id,
        workflow_type=DEPLOYMENT,
        version=1,
        run_input={"case_id": case.id, "deployment_id": d.id},
        actor_id=actor_id,
        idempotency_key=f"delivery-deploy:{d.id}",
    )
    d.run_id = run.id
    case.current_deployment_id = d.id
    audit.record(
        db,
        action="delivery.deployment.requested",
        resource_type="delivery_deployment",
        resource_id=d.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        user_id=actor_id,
        metadata={"environment": env.name, "kind": env.kind, "release": r.version, "plan_sha256": d.plan_sha256},
    )
    db.commit()
    return d


def _deployment_of(ctx: TaskContext) -> DeliveryDeployment:
    d = ctx.db.get(DeliveryDeployment, str(ctx.run_input.get("deployment_id", "")), populate_existing=True)
    if d is None or d.project_id != ctx.project_id:
        raise TaskFailure("DEPLOYMENT_NOT_FOUND", "The deployment is missing.", retryable=False)
    return d


def _dep_set(session: Session, deployment_id: str, **values: Any) -> None:
    session.execute(
        update(DeliveryDeployment).where(DeliveryDeployment.id == deployment_id).values(updated_at=_now(), **values)
    )


class DeployPlanHandler(_Handler):
    task_type = "delivery.deploy_plan"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, d = self._case(ctx), _deployment_of(ctx)
        ctx.db.rollback()
        if d.state != "planned":
            return TaskOutcome.succeeded(state=d.state)
        if not deployable(case) or case.current_deployment_id != d.id:
            self._write(ctx, lambda s: _dep_set(s, d.id, state="cancelled", completed_at=_now()))
            return TaskOutcome.succeeded(halted=True, state=case.state)
        if d.plan.get("requires_approval"):
            self._move(
                ctx,
                case.id,
                "AWAITING_APPROVAL",
                f"deployment to {d.plan['environment']['name']} needs an explicit admin approval",
                details={"deployment_id": d.id, "plan_sha256": d.plan_sha256},
                stage="deployment",
                extra=lambda s: _dep_set(s, d.id, state="awaiting_approval"),
                expected=DEPLOYABLE,
            )
            return TaskOutcome.succeeded(requires_approval=True)
        self._write(
            ctx,
            lambda s: _dep_set(
                s, d.id, state="approved", status_detail={"approval": "not required by the environment policy"}
            ),
        )
        return TaskOutcome.succeeded(requires_approval=False)


class DeployApprovalHandler(_Handler):
    task_type = "delivery.deploy_approval"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, d = self._case(ctx), _deployment_of(ctx)
        ctx.db.rollback()
        if case.state == "AWAITING_APPROVAL" and case.stage == "deployment":
            raise TaskSuspended(
                "waiting for the deployment approval", lambda s: _case_state(s, case.id) == "AWAITING_APPROVAL"
            )
        if d.state == "approved":
            return TaskOutcome.succeeded(approved=True)
        return TaskOutcome.succeeded(halted=True, state=case.state)


class DeployHandler(_Handler):
    task_type = "delivery.deploy"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, d = self._case(ctx), _deployment_of(ctx)
        if d.state not in ("approved", "deploying") or case.current_deployment_id != d.id:
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        db = ctx.db
        target = db.get(DeliveryTarget, d.target_id)
        env = db.get(DeliveryEnvironment, d.environment_id)
        r = db.get(DeliveryRelease, d.release_id)
        assert target is not None and env is not None and r is not None
        approval = (
            valid_approval(db, case.id, "deployment", d.plan_sha256, d.id) if d.plan.get("requires_approval") else None
        )
        refs = list(db.execute(select(DeliverySecretRef).where(DeliverySecretRef.environment_id == env.id)).scalars())
        art_row = artifacts.get_for_project(db, case.project_id, r.artifact_id or "")
        tdict = target_dict(target)
        try:
            artifact = artifacts.read(db, art_row).data if art_row else None
        except artifacts.ArtifactIntegrityError:
            artifact = None
        ref_rows = [(x.id, x.name, x.provider, x.locator) for x in refs]
        ctx.db.rollback()

        def fail(code: str, message: str, target_state: str = "FAILED") -> TaskOutcome:
            return self._halt(
                ctx,
                case.id,
                target_state,
                code,
                message,
                extra=lambda s: _dep_set(
                    s, d.id, state="failed", completed_at=_now(), status_detail={"code": code, "message": message[:500]}
                ),
            )

        # Record the attempt first (case DEPLOYING), so every refusal below is a legal DEPLOYING -> FAILED transition
        # with the deployment marked failed; the provider is only called after every check has passed (Phase 11 fix:
        # an integrity failure used to crash on ARTIFACT_READY -> FAILED and leave the deployment stuck "approved").
        if case.state != "DEPLOYING":
            self._move(
                ctx,
                case.id,
                "DEPLOYING",
                f"deploying {r.version} to {env.name}",
                details={"deployment_id": d.id, "artifact_sha256": d.artifact_sha256},
                expected=("APPROVED",) + DEPLOYABLE,
                stage="deployment",
                extra=lambda s: _dep_set(s, d.id, state="deploying", approval_id=approval.id if approval else None),
            )
        if d.plan.get("requires_approval") and approval is None:
            return fail("APPROVAL_INVALID", "No valid approval for this exact deployment plan; nothing was deployed.")
        if artifact is None or hashlib.sha256(artifact).hexdigest() != d.artifact_sha256:
            return fail("ARTIFACT_INTEGRITY_FAILED", "The release artifact failed verification; nothing was deployed.")
        secrets: dict[str, str] = {}
        provider_secret = get_secret_provider()
        for ref_id, name, kind, locator in ref_rows:
            if kind == "managed":
                # Platform secret (Phase 12): re-checked against this exact organization, project, environment and
                # purpose, active and at its current version; every access audited, the value never stored.
                from src.platform.database import get_session_factory
                from src.platform.secrets import service as platform_secrets

                sdb = get_session_factory()()
                try:
                    secrets[name] = platform_secrets.resolve(
                        sdb,
                        locator,
                        organization_id=case.organization_id,
                        project_id=case.project_id,
                        environment_id=env.id,
                        purpose="deployment",
                        actor=f"delivery:{d.id}",
                    )
                except platform_secrets.SecretError as exc:
                    return fail(exc.code, f"Secret {name}: {exc.message}; nothing was deployed.")
                finally:
                    sdb.close()
                self._write(ctx, _touch_ref(ref_id))
                continue
            if kind != "dev_env" or provider_secret.name != "dev_env":
                return fail(
                    "SECRET_PROVIDER_UNAVAILABLE",
                    f"Secret {name} cannot be resolved: no secret provider for "
                    f"{kind!r} references is configured; nothing was deployed (fail closed).",
                )
            try:
                secrets[name] = provider_secret.resolve(locator)
            except ProviderError as exc:
                return fail(exc.code, f"Secret {name}: {exc.message}; nothing was deployed.")
            self._write(ctx, _touch_ref(ref_id))
        try:
            provider = deployment_provider(target.provider)
            pid = provider.submit(
                tdict,
                idempotency_key=f"delivery-deploy:{d.id}",
                artifact=artifact,
                artifact_sha256=d.artifact_sha256,
                metadata={"release": r.version, "commit": r.commit_sha, "case": case.id, "environment": env.name},
                secrets=secrets,
            )
            status = provider.status(tdict, pid)
        except ProviderError as exc:
            if exc.retryable and ctx.attempt_number < 5:
                raise TaskFailure(exc.code, exc.message, retryable=True) from None
            return fail(exc.code, exc.message)
        finally:
            secrets.clear()
        self._write(ctx, lambda s: _dep_set(s, d.id, provider_deployment_id=pid))
        if status.state in ("pending", "running"):
            raise TaskFailure("DEPLOYMENT_PENDING", "The provider has not finished the deployment yet.", retryable=True)
        if status.state != "ready":
            return fail("DEPLOYMENT_FAILED", f"The provider reported {status.state}.")
        if status.artifact_sha256 != d.artifact_sha256:
            return fail(
                "DEPLOYED_ARTIFACT_MISMATCH",
                "The provider runs a different artifact than the approved one.",
                "NEEDS_HUMAN_REVIEW",
            )
        self._move(
            ctx,
            case.id,
            "DEPLOYED",
            f"{r.version} deployed to {env.name} (provider {target.provider})",
            details={"deployment_id": d.id, "provider_deployment_id": pid},
            expected="DEPLOYING",
            extra=lambda s: _dep_set(
                s,
                d.id,
                state="deployed",
                url=status.url,
                status_detail={"provider_state": status.state, **status.detail},
            ),
        )
        return TaskOutcome.succeeded(provider_deployment_id=pid)


def run_health(target: DeliveryTarget, provider_deployment_id: str) -> dict[str, Any]:
    """Provider health plus the registered HTTP check. PASS / FAIL / INCOMPLETE (no available check)."""
    checks: list[dict[str, Any]] = []
    tdict = target_dict(target)
    try:
        h = deployment_provider(target.provider).health(tdict, provider_deployment_id)
        checks.append({"kind": "provider", "available": h.available, "healthy": h.healthy, **h.detail})
    except ProviderError as exc:
        checks.append({"kind": "provider", "available": False, "healthy": False, "code": exc.code})
    if target.health_url:
        checks.append(HTTP_HEALTH_CHECK(target.health_url, list(target.allowed_hosts or [])))
    available = [c for c in checks if c.get("available")]
    if any(not c.get("healthy") for c in available):
        status = "FAIL"
    elif not available:
        status = "INCOMPLETE"
    else:
        status = "PASS"
    return {"status": status, "checks": checks, "checked_at": _now().isoformat()}


class VerifyHandler(_Handler):
    task_type = "delivery.verify"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, d = self._case(ctx), _deployment_of(ctx)
        if case.state not in ("DEPLOYED", "VERIFYING") or case.current_deployment_id != d.id:
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        target = ctx.db.get(DeliveryTarget, d.target_id)
        env = ctx.db.get(DeliveryEnvironment, d.environment_id)
        assert target is not None and env is not None
        ctx.db.rollback()
        if case.state == "DEPLOYED":
            self._move(
                ctx,
                case.id,
                "VERIFYING",
                "verifying deployment health",
                expected="DEPLOYED",
                extra=lambda s: _dep_set(s, d.id, state="verifying"),
            )
        result = run_health(target, str(d.provider_deployment_id))
        if result["status"] == "PASS":
            self._move(
                ctx,
                case.id,
                "SUCCEEDED",
                f"deployment to {env.name} verified healthy",
                details={"deployment_id": d.id, "health": "PASS"},
                expected="VERIFYING",
                outcome="SUCCEEDED",
                failure_code=None,
                failure_message=None,
                completed_at=_now(),
                extra=lambda s: _dep_set(s, d.id, state="succeeded", health=result, completed_at=_now()),
            )
            return TaskOutcome.succeeded(health="PASS")
        if result["status"] == "INCOMPLETE":
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "HEALTH_INCOMPLETE",
                "No health check was available; the deployment is not reported as successful.",
                extra=lambda s: _dep_set(s, d.id, state="needs_review", health=result),
            )
        self._halt(
            ctx,
            case.id,
            "FAILED",
            "HEALTH_CHECK_FAILED",
            f"Deployment to {env.name} is unhealthy.",
            extra=lambda s: _dep_set(s, d.id, state="failed", health=result, completed_at=_now()),
        )
        if env.rollback == "automatic_on_failed_health" and d.previous_deployment_id:
            try:
                self._write(
                    ctx,
                    lambda s: perform_rollback(
                        s,
                        d.id,
                        actor="delivery",
                        reason="automatic rollback after a failed health check",
                        run_id=ctx.run_id,
                    ),
                )
            except DeliveryError as exc:
                logger.warning("automatic rollback not performed: %s", exc.message)
        return TaskOutcome.succeeded(health=result["status"])


class DeployReportHandler(_ReportHandler):
    task_type = "delivery.deploy_report"
    kind = "deployment"


# ── rollback ─────────────────────────────────────────────────────────────────


def perform_rollback(
    session: Session, deployment_id: str, *, actor: str, reason: str, run_id: str | None = None
) -> DeliveryDeployment:
    """Restores the previous verified deployment in the same environment; verifies health; reports limitations."""
    d = session.get(DeliveryDeployment, deployment_id)
    assert d is not None
    case = session.get(DeliveryCase, d.case_id, populate_existing=True)
    assert case is not None
    if case.current_deployment_id != d.id or case.state not in ("SUCCEEDED", "FAILED", "NEEDS_HUMAN_REVIEW"):
        raise DeliveryError(
            "ROLLBACK_NOT_POSSIBLE", f"This deployment cannot be rolled back now (case is {case.state})."
        )
    previous = session.get(DeliveryDeployment, d.previous_deployment_id or "")
    if previous is None or previous.state not in ("succeeded", "rolled_back") or not previous.provider_deployment_id:
        raise DeliveryError(
            "ROLLBACK_TARGET_MISSING", "There is no previous verified deployment in this environment to restore."
        )
    target = session.get(DeliveryTarget, d.target_id)
    assert target is not None
    provider = deployment_provider(target.provider)
    if not provider.supports_rollback:
        raise DeliveryError("ROLLBACK_NOT_SUPPORTED", "The deployment provider does not support rollback.")
    transition(
        session,
        case.id,
        "ROLLING_BACK",
        actor=actor,
        reason=reason,
        run_id=run_id,
        details={"deployment_id": d.id, "restore": previous.id},
    )
    rb = DeliveryDeployment(
        case_id=case.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        release_id=previous.release_id,
        environment_id=d.environment_id,
        target_id=d.target_id,
        kind="rollback",
        state="deploying",
        plan={"rollback_of": d.id, "restore": previous.id, "limitations": ROLLBACK_LIMITATIONS},
        plan_sha256=sha256_hex({"rollback_of": d.id, "restore": previous.id}),
        artifact_sha256=previous.artifact_sha256,
        status_detail={},
        health={},
        previous_deployment_id=d.id,
        rollback_of_id=d.id,
        created_by=actor[5:] if actor.startswith("user:") else None,
    )
    session.add(rb)
    session.flush()
    try:
        pid = provider.rollback(
            target_dict(target),
            idempotency_key=f"delivery-rollback:{d.id}",
            to_deployment_id=str(previous.provider_deployment_id),
        )
    except ProviderError as exc:
        rb.state, rb.status_detail = "failed", {"code": exc.code, "message": exc.message}
        transition(
            session,
            case.id,
            "NEEDS_HUMAN_REVIEW",
            actor=actor,
            reason=f"rollback failed: {exc.message}",
            run_id=run_id,
            failure_code=exc.code,
            failure_message=exc.message,
            outcome="NEEDS_HUMAN_REVIEW",
        )
        return rb
    rb.provider_deployment_id = pid
    result = run_health(target, pid)
    rb.health = result
    rb.status_detail = {"limitations": ROLLBACK_LIMITATIONS}
    if result["status"] == "PASS":
        rb.state, rb.completed_at = "succeeded", _now()
        d.state = "rolled_back"
        transition(
            session,
            case.id,
            "ROLLED_BACK",
            actor=actor,
            reason="previous deployment restored and verified healthy",
            run_id=run_id,
            details={"rollback_deployment_id": rb.id, "health": "PASS", "limitations": ROLLBACK_LIMITATIONS},
            current_deployment_id=rb.id,
            outcome="ROLLED_BACK",
            completed_at=_now(),
        )
    else:
        rb.state = "needs_review"
        transition(
            session,
            case.id,
            "NEEDS_HUMAN_REVIEW",
            actor=actor,
            reason=f"rollback submitted but health is {result['status']}",
            run_id=run_id,
            current_deployment_id=rb.id,
            failure_code="ROLLBACK_NOT_VERIFIED",
            failure_message="The restored deployment could not be verified healthy.",
            outcome="NEEDS_HUMAN_REVIEW",
        )
    audit.record(
        session,
        action="delivery.deployment.rolled_back",
        resource_type="delivery_deployment",
        resource_id=d.id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        user_id=actor[5:] if actor.startswith("user:") else None,
        metadata={"rollback_deployment_id": rb.id, "restored": previous.id, "health": result["status"]},
    )
    session.flush()
    return rb


# ── reports ──────────────────────────────────────────────────────────────────


def case_view(c: DeliveryCase) -> dict[str, Any]:
    return {
        "id": c.id,
        "project_id": c.project_id,
        "state": c.state,
        "state_version": c.state_version,
        "stage": c.stage,
        "quality_run_id": c.quality_run_id,
        "gate_decision_id": c.gate_decision_id,
        "recovery_case_id": c.recovery_case_id,
        "snapshot_id": c.snapshot_id,
        "revision_sha256": c.revision_sha256,
        "repository_id": c.repository_id,
        "branch": c.branch,
        "branch_mode": c.branch_mode,
        "base_head_sha": c.base_head_sha,
        "changeset_sha256": c.changeset_sha256,
        "changeset_summary": (c.changeset or {}).get("summary"),
        "commit_sha": c.commit_sha,
        "commit_message": c.commit_message,
        "pushed_at": c.pushed_at.isoformat() if c.pushed_at else None,
        "eligibility": c.eligibility,
        "waiver": c.waiver,
        "policy_version": c.policy_version,
        "current_release_id": c.current_release_id,
        "current_deployment_id": c.current_deployment_id,
        "outcome": c.outcome,
        "failure_code": c.failure_code,
        "failure_message": c.failure_message,
        "validation_run_id": c.validation_run_id,
        "created_by": c.created_by,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "completed_at": c.completed_at.isoformat() if c.completed_at else None,
    }


def release_view(r: DeliveryRelease) -> dict[str, Any]:
    return {
        "id": r.id,
        "case_id": r.case_id,
        "identity": r.identity,
        "version": r.version,
        "state": r.state,
        "commit_sha": r.commit_sha,
        "revision_sha256": r.revision_sha256,
        "quality_run_id": r.quality_run_id,
        "notes": r.notes,
        "build_run_id": r.build_run_id,
        "build_job_id": r.build_job_id,
        "artifact_id": r.artifact_id,
        "artifact_sha256": r.artifact_sha256,
        "provenance_artifact_id": (r.provenance or {}).get("provenance_artifact_id"),
        "approved_by": r.approved_by,
        "approved_at": r.approved_at.isoformat() if r.approved_at else None,
        "failure_code": r.failure_code,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def deployment_view(d: DeliveryDeployment) -> dict[str, Any]:
    return {
        "id": d.id,
        "case_id": d.case_id,
        "release_id": d.release_id,
        "environment_id": d.environment_id,
        "target_id": d.target_id,
        "kind": d.kind,
        "state": d.state,
        "plan": d.plan,
        "plan_sha256": d.plan_sha256,
        "artifact_sha256": d.artifact_sha256,
        "run_id": d.run_id,
        "provider_deployment_id": d.provider_deployment_id,
        "url": d.url,
        "status_detail": d.status_detail,
        "health": d.health,
        "previous_deployment_id": d.previous_deployment_id,
        "rollback_of_id": d.rollback_of_id,
        "approval_id": d.approval_id,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "completed_at": d.completed_at.isoformat() if d.completed_at else None,
    }


def approval_view(a: DeliveryApproval) -> dict[str, Any]:
    return {
        "id": a.id,
        "stage": a.stage,
        "subject_id": a.subject_id,
        "subject_sha256": a.subject_sha256,
        "decision": a.decision,
        "note": a.note,
        "decided_by": a.decided_by,
        "created_at": a.created_at.isoformat(),
        "invalidated_at": a.invalidated_at.isoformat() if a.invalidated_at else None,
        "invalidation_reason": a.invalidation_reason,
    }


def events_of(session: Session, case_id: str) -> list[dict[str, Any]]:
    return [
        {
            "seq": e.seq,
            "from": e.from_state,
            "to": e.to_state,
            "actor": e.actor,
            "reason": e.reason,
            "details": e.details,
            "at": e.created_at.isoformat(),
        }
        for e in session.execute(
            select(DeliveryEvent).where(DeliveryEvent.case_id == case_id).order_by(DeliveryEvent.seq)
        ).scalars()
    ]


def report_document(session: Session, case_id: str) -> dict[str, Any]:
    c = session.get(DeliveryCase, case_id, populate_existing=True)
    assert c is not None
    q = session.get(QualityRun, c.quality_run_id)
    repo = session.get(DeliveryRepository, c.repository_id)
    releases = list(
        session.execute(
            select(DeliveryRelease).where(DeliveryRelease.case_id == c.id).order_by(DeliveryRelease.created_at)
        ).scalars()
    )
    deployments = list(
        session.execute(
            select(DeliveryDeployment).where(DeliveryDeployment.case_id == c.id).order_by(DeliveryDeployment.created_at)
        ).scalars()
    )
    envs = {
        e.id: e
        for e in session.execute(
            select(DeliveryEnvironment).where(DeliveryEnvironment.project_id == c.project_id)
        ).scalars()
    }
    targets = {
        t.id: t
        for t in session.execute(select(DeliveryTarget).where(DeliveryTarget.project_id == c.project_id)).scalars()
    }
    approvals = list(
        session.execute(
            select(DeliveryApproval).where(DeliveryApproval.case_id == c.id).order_by(DeliveryApproval.created_at)
        ).scalars()
    )
    integrations = []
    if repo is not None and repo.provider == "fake":
        integrations.append(
            "repository provider: fake (deterministic test/development provider, NOT a live repository)"
        )
    if any(targets.get(d.target_id) and targets[d.target_id].provider == "fake" for d in deployments):
        integrations.append(
            "deployment provider: fake (deterministic test/development provider, NOT a live deployment)"
        )
    return {
        "schema": SCHEMA_REPORT,
        "delivery_version": DELIVERY_VERSION,
        "generated_at": _now().isoformat(),
        "case": case_view(c),
        "chain": {
            "source": {
                "snapshot_id": c.snapshot_id,
                "revision_sha256": c.revision_sha256,
                "manifest_artifact_id": c.manifest_artifact_id,
            },
            "quality": quality_facts(session, q) if q else None,
            "recovery": recovery_facts(session, c.project_id, c.recovery_case_id),
            "eligibility": c.eligibility,
            "waiver": c.waiver or None,
            "approvals": [approval_view(a) for a in approvals],
            "repository": {
                **(repo_dict(repo) if repo else {}),
                "branch": c.branch,
                "branch_mode": c.branch_mode,
                "base_head_sha": c.base_head_sha,
                "changeset_sha256": c.changeset_sha256,
                "changeset_artifact_id": (c.changeset or {}).get("artifact_id"),
                "summary": (c.changeset or {}).get("summary"),
                "files": [
                    {k: f.get(k) for k in ("path", "op", "status", "new_git_sha")}
                    for f in (c.changeset or {}).get("files", [])
                ][:500],
                "commit_sha": c.commit_sha,
                "pushed_at": c.pushed_at.isoformat() if c.pushed_at else None,
            },
            "releases": [release_view(r) for r in releases],
            "deployments": [
                {
                    **deployment_view(d),
                    "environment": envs[d.environment_id].name if d.environment_id in envs else None,
                    "environment_kind": envs[d.environment_id].kind if d.environment_id in envs else None,
                    "target": targets[d.target_id].name if d.target_id in targets else None,
                }
                for d in deployments
            ],
        },
        "integrations": integrations,
        "limitations": [
            "Builds support Python source archives only (no wheels, no other ecosystems).",
            "No production secret vault is integrated: deployments that need secrets fail closed in production.",
            *ROLLBACK_LIMITATIONS,
        ],
        "history": events_of(session, c.id),
    }


def render_markdown(doc: dict[str, Any]) -> str:
    c, ch = doc["case"], doc["chain"]
    q = ch.get("quality") or {}
    lines = [
        f"# Delivery report — case {c['id']}",
        "",
        f"**State:** {c['state']} (stage {c['stage']})  ",
        f"**Policy:** {c['policy_version']}  ",
        f"**Generated:** {doc['generated_at']}",
        "",
    ]
    if doc["integrations"]:
        lines += ["> " + i for i in doc["integrations"]] + [""]
    lines += [
        "## Source",
        f"- Snapshot `{ch['source']['snapshot_id']}`",
        f"- Verified revision `{ch['source']['revision_sha256']}`",
        "",
        "## Quality",
        f"- Run `{q.get('id')}` ({q.get('profile_id')}), gate **{q.get('gate_outcome')}** "
        f"(decision `{q.get('gate_decision_id')}`)",
    ]
    if ch.get("waiver"):
        lines.append(f"- Gate waiver: {ch['waiver']}")
    rec = ch.get("recovery")
    lines += [
        "",
        "## Recovery",
        f"- Case `{rec['id']}`: {rec['state']} ({rec.get('outcome')})" if rec else "- No recovery case",
        "",
        "## Approvals",
    ]
    lines += [
        f"- {a['stage']}: {a['decision']} by `{a['decided_by']}` for `{a['subject_sha256'][:16]}`"
        + (f" (invalidated: {a['invalidation_reason']})" if a["invalidated_at"] else "")
        for a in ch["approvals"]
    ] or ["- none"]
    r = ch["repository"]
    lines += [
        "",
        "## Repository",
        f"- {r.get('provider')}: `{r.get('full_name')}` branch `{r.get('branch')}` ({r.get('branch_mode')})",
        f"- Base head `{r.get('base_head_sha')}`",
        f"- Change set `{r.get('changeset_sha256')}`: {r.get('summary')}",
        f"- Commit `{r.get('commit_sha')}`, pushed {r.get('pushed_at')}",
        "",
    ]
    lines += [f"  - {f['op']} `{f['path']}` ({f['status']})" for f in r.get("files", [])[:100]]
    lines += ["", "## Releases"]
    lines += [
        f"- {x['version']} ({x['state']}): artifact `{x['artifact_sha256']}`, provenance "
        f"`{x['provenance_artifact_id']}`"
        for x in ch["releases"]
    ] or ["- none"]
    lines += ["", "## Deployments"]
    lines += [
        f"- {d['kind']} to {d['environment']} ({d['environment_kind']}, target {d['target']}): **{d['state']}**,"
        f" health {(d['health'] or {}).get('status', 'n/a')}, artifact `{d['artifact_sha256'][:16]}`"
        for d in ch["deployments"]
    ] or ["- none"]
    lines += ["", "## Limitations"] + [f"- {x}" for x in doc["limitations"]]
    lines += ["", "## History"] + [
        f"{e['seq']}. {e['from']} → {e['to']} ({e['actor']}): {e['reason']}" for e in doc["history"]
    ]
    return "\n".join(lines) + "\n"


def store_report(
    session: Session, case_id: str, kind: str, *, run_id: str | None = None, task_id: str | None = None
) -> list[str]:
    c = session.get(DeliveryCase, case_id)
    assert c is not None
    doc = report_document(session, case_id)
    ids = []
    for fmt, data, media in (
        ("json", canonical_bytes(doc), "application/json"),
        ("markdown", render_markdown(doc).encode(), "text/markdown"),
    ):
        art = artifacts.register(
            session,
            organization_id=c.organization_id,
            project_id=c.project_id,
            artifact_type="delivery_report",
            name=f"delivery-{kind}-{case_id[:8]}.{fmt}",
            data=data,
            media_type=media,
            run_id=run_id,
            task_id=task_id,
            metadata={"case_id": case_id, "kind": kind, "format": fmt},
            created_by=c.created_by,
        )
        session.add(
            DeliveryReport(
                case_id=case_id,
                project_id=c.project_id,
                kind=kind,
                format=fmt,
                artifact_id=art.id,
                sha256=art.sha256,
                created_at=_now(),
            )
        )
        ids.append(art.id)
    session.flush()
    return ids


# ── cancellation, wake-up, reconcile ─────────────────────────────────────────


def case_runs(db: Session, case: DeliveryCase) -> list[str]:
    runs = [case.validation_run_id] if case.validation_run_id else []
    runs += [
        r for (r,) in db.execute(select(DeliveryRelease.build_run_id).where(DeliveryRelease.case_id == case.id)) if r
    ]
    runs += [
        r for (r,) in db.execute(select(DeliveryDeployment.run_id).where(DeliveryDeployment.case_id == case.id)) if r
    ]
    return runs


def cancel_case(db: Session, registry: Any, case_id: str, *, actor: str, reason: str) -> DeliveryCase:
    case = db.get(DeliveryCase, case_id)
    assert case is not None
    runs = case_runs(db, case)
    children = [r for (r,) in db.execute(select(DeliveryLink.child_run_id).where(DeliveryLink.case_id == case_id))]
    transition(db, case_id, "CANCELLED", actor=actor, reason=reason, completed_at=_now(), outcome="CANCELLED")
    for stage in ("repository", "deployment"):
        invalidate_approvals(db, case_id, stage, "case cancelled")
    db.execute(
        update(DeliveryDeployment)
        .where(
            DeliveryDeployment.case_id == case_id,
            DeliveryDeployment.state.in_(("planned", "awaiting_approval", "approved")),
        )
        .values(state="cancelled")
    )
    db.execute(
        update(DeliveryRelease)
        .where(DeliveryRelease.case_id == case_id, DeliveryRelease.state.in_(("draft", "building")))
        .values(state="cancelled")
    )
    db.commit()
    for r in sorted(set(runs)):
        run = db.get(WorkflowRun, r)
        if run is not None and run.status not in states.RUN_TERMINAL:
            try:
                boom.cancel_run(db, registry, r, actor=actor)
            except boom.InvalidRunState:
                db.rollback()
    for child in children:
        run = db.get(WorkflowRun, child)
        if run is None or run.status in states.RUN_TERMINAL:
            continue
        job = db.execute(select(SandboxJob).where(SandboxJob.run_id == child)).scalar_one_or_none()
        if job is not None:
            cancel_job(db, registry, job.id, actor="system:delivery")
    db.expire_all()
    refreshed = db.get(DeliveryCase, case_id)
    assert refreshed is not None
    return refreshed


def release_waiting(db: Session, registry: Any, run_id: str | None, task_key: str, actor: str) -> bool:
    if not run_id:
        return False
    task = db.execute(select(Task).where(Task.run_id == run_id, Task.key == task_key)).scalar_one_or_none()
    if task is None or task.status != states.WAITING_APPROVAL:
        return False
    try:
        boom.release_suspended(db, registry, run_id, task.id, actor=actor)
        return True
    except boom.InvalidRunState:
        db.rollback()
        return False


def wake(session_factory: Callable[[], Session], registry: Any, child_run_id: str) -> bool:
    db = session_factory()
    try:
        link = db.execute(select(DeliveryLink).where(DeliveryLink.child_run_id == child_run_id)).scalar_one_or_none()
        if link is None or not _child_settled(db, link.child_run_id):
            return False
        return release_waiting(db, registry, link.run_id, link.task_key, "system:delivery")
    finally:
        db.close()


def reconcile(session_factory: Callable[[], Session], registry: Any, project_id: str | None = None) -> dict[str, Any]:
    db = session_factory()
    woken = []
    try:
        stmt = select(DeliveryLink)
        if project_id:
            stmt = stmt.where(DeliveryLink.project_id == project_id)
        for link in list(db.execute(stmt).scalars()):
            if _child_settled(db, link.child_run_id) and release_waiting(
                db, registry, link.run_id, link.task_key, "system:delivery"
            ):
                woken.append(f"{link.case_id}:{link.task_key}")
        cases = select(DeliveryCase).where(DeliveryCase.state.not_in(("AWAITING_APPROVAL",)))
        if project_id:
            cases = cases.where(DeliveryCase.project_id == project_id)
        for c in list(db.execute(cases).scalars()):  # decisions whose wake-up was missed
            if release_waiting(db, registry, c.validation_run_id, "approval", "system:delivery"):
                woken.append(f"{c.id}:approval")
            for (run_id,) in db.execute(select(DeliveryDeployment.run_id).where(DeliveryDeployment.case_id == c.id)):
                if release_waiting(db, registry, run_id, "approval", "system:delivery"):
                    woken.append(f"{c.id}:deploy-approval")
    finally:
        db.close()
    return {"woken": woken}


def _hook(session_factory: Callable[[], Session], registry: Any) -> Callable[[Session, Any], None]:
    def on_run_finished(db: Session, run: Any) -> None:
        if run.workflow_type != SANDBOX_WORKFLOW:
            return
        run_id = run.id

        def after_commit(_session: Session) -> None:
            try:
                wake(session_factory, registry, run_id)
            except Exception:  # noqa: BLE001 — POST /delivery/reconcile wakes anything missed
                logger.exception("delivery post-commit hook failed for run %s", run_id)

        event.listen(db, "after_commit", after_commit, once=True)

    return on_run_finished


def register(registry: Any, session_factory: Callable[[], Session]) -> None:
    handlers: list[_Handler] = [
        ValidateHandler(session_factory, registry),
        RepositoryApprovalHandler(session_factory, registry),
        ApplyHandler(session_factory, registry),
        CommitHandler(session_factory, registry),
        PushHandler(session_factory, registry),
        RepositoryReportHandler(session_factory, registry),
        ReleasePrepareHandler(session_factory, registry),
        BuildHandler(session_factory, registry),
        CollectHandler(session_factory, registry),
        ReleaseReportHandler(session_factory, registry),
        DeployPlanHandler(session_factory, registry),
        DeployApprovalHandler(session_factory, registry),
        DeployHandler(session_factory, registry),
        VerifyHandler(session_factory, registry),
        DeployReportHandler(session_factory, registry),
    ]
    for h in handlers:
        registry.register_handler(h)
    for wf in (repository_workflow(), release_workflow(), deployment_workflow()):
        registry.register_workflow(wf)
        registry.set_workflow_owner(wf.workflow_type, "delivery")
    registry.add_run_finished_hook(_hook(session_factory, registry))
    install_fake_runtime_support()


def install_fake_runtime_support() -> None:
    if get_settings().sandbox_backend != "fake":
        return
    from src.sandbox.fake_backend import STATE

    if builds.fake_build_emulator not in STATE.emulators:
        STATE.emulators.append(builds.fake_build_emulator)
