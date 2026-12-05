"""
Recovery Engine on Boom (Phase 8, ADR-017).

recovery_analysis@1   init -> context -> classify -> diagnose -> propose -> validate -> report
recovery_proposal@1   propose -> validate -> report                (a new proposal revision for a case)
recovery_repair@1     authorize -> prepare -> apply -> capture -> verify -> compare -> outcome
                      -> rollback -> report -> cleanup              (one per approved proposal: an attempt)

- Classification and validation are deterministic. The Root-Cause Analyst and
  Repair Planner agents run as child `agent_execution@1` runs (metered, bounded,
  read-only tools); their output is untrusted until validated.
- Approval happens between workflows, through the API, by an owner/admin, for
  an exact proposal hash. No step approves anything.
- `apply` runs the patch harness as an Assembly Sandbox job; `capture` verifies
  every resulting hash before writing a NEW revision of a private repair
  workspace. `verify` starts a Quality Guardian run on exactly that revision
  (plan approval delegated from the human approval, bound to revision,
  profile and harness hashes). Steps waiting on child runs suspend (no worker
  held) and are woken by the run-finished hook; reconcile recovers misses.
- Case state changes are compare-and-set, recorded in recovery_case_events,
  emitted on the Boom run and audited. Every step write is fenced.
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from src.agents.models import AgentExecution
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
from src.intelligence.contracts import canonical_bytes, sha256_hex
from src.platform.artifacts import service as artifacts
from src.platform.services import audit
from src.platform.usage.models import UsageLedgerEntry
from src.project_intel.service import BlobStore, ImportFailure
from src.quality import source as qsource
from src.quality.contracts import QualityRunRequest
from src.quality.models import QualityCheck, QualityFinding, QualityGateDecision, QualityRun
from src.recovery import baseline, classify, compare, context, diagnosis, harness, patches, proposals, repairs, risk
from src.recovery import policy as rpolicy
from src.recovery import report as reports
from src.recovery.contracts import (
    HALTED,
    OUTCOME_TO_STATE,
    RECOVERY_VERSION,
    RecoveryError,
    check_transition,
)
from src.recovery.models import (
    RecoveryApproval,
    RecoveryAttempt,
    RecoveryCase,
    RecoveryCaseEvent,
    RecoveryLink,
    RecoveryPolicyRecord,
    RecoveryProposal,
    RecoveryReport,
)
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import TERMINAL_JOB_STATES, SandboxJob, SandboxWorkspace

from . import quality as qg
from .agents import AGENT_WORKFLOW, ensure_execution, execution_input
from .project_intel import _fenced
from .sandbox import WORKFLOW as SANDBOX_WORKFLOW
from .sandbox import cancel_job, create_execution

logger = logging.getLogger("buildsphere.recovery")
ANALYSIS = "recovery_analysis"
PROPOSAL = "recovery_proposal"
REPAIR = "recovery_repair"
WORKFLOWS = (ANALYSIS, PROPOSAL, REPAIR)
ROOT_CAUSE_AGENT = ("root_cause_analyst", 1)
PLANNER_AGENT = ("repair_planner", 1)


def _now() -> datetime:
    return datetime.now(UTC)


def _t(
    key: str, after: tuple[str, ...], *, attempts: int = 3, timeout: int = 600, total: int | None = None
) -> TaskSpec:
    return TaskSpec(
        key,
        f"recovery.{key}",
        depends_on=tuple((a, "succeeded") for a in after),
        max_attempts=attempts,
        attempt_timeout_seconds=timeout,
        total_timeout_seconds=total or timeout * 3,
        retry_base_seconds=5.0,
        retry_cap_seconds=60.0,
    )


def analysis_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        ANALYSIS,
        1,
        (
            _t("init", ()),
            _t("context", ("init",)),
            _t("classify", ("context",)),
            _t("diagnose", ("classify",), total=4 * 3600),
            _t("propose", ("diagnose",), total=4 * 3600),
            _t("validate", ("propose",)),
            _t("report", ("validate",)),
        ),
        description="Recovery Engine: evidence, classification, diagnosis, proposal",
    )


def proposal_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        PROPOSAL,
        1,
        (
            _t("propose", (), total=4 * 3600),
            _t("validate", ("propose",)),
            _t("report", ("validate",)),
        ),
        description="Recovery Engine: a new proposal revision",
    )


def repair_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        REPAIR,
        1,
        (
            _t("authorize", ()),
            _t("prepare", ("authorize",)),
            _t("apply", ("prepare",), total=4 * 3600),
            _t("capture", ("apply",)),
            _t("verify", ("capture",), total=8 * 3600),
            _t("compare", ("verify",)),
            _t("outcome", ("compare",)),
            _t("rollback", ("outcome",)),
            _t("report", ("rollback",)),
            _t("cleanup", ("report",), attempts=8, timeout=300, total=3600),
        ),
        description="Recovery Engine: apply an approved proposal in the sandbox and verify it",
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
    expected: str | None = None,
    run_id: str | None = None,
    task_id: str | None = None,
    **changes: Any,
) -> RecoveryCase:
    """Compare-and-set state change, recorded, emitted and audited. Raises StaleState/IllegalTransition."""
    case = session.get(RecoveryCase, case_id, populate_existing=True)
    assert case is not None
    if expected is not None and case.state != expected:
        raise StaleState(f"case is {case.state}, expected {expected}")
    check_transition(case.state, target)
    if target == "VERIFIED":
        _assert_verified(session, case_id)
    before, version = case.state, case.state_version
    result = session.execute(
        update(RecoveryCase)
        .where(RecoveryCase.id == case_id, RecoveryCase.state == before, RecoveryCase.state_version == version)
        .values(state=target, state_version=version + 1, updated_at=_now(), **changes)
    )
    if result.rowcount != 1:
        raise StaleState("the case changed concurrently")
    seq = (
        session.execute(select(func.max(RecoveryCaseEvent.seq)).where(RecoveryCaseEvent.case_id == case_id)).scalar()
        or 0
    ) + 1
    session.add(
        RecoveryCaseEvent(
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
        action=f"recovery.case.{target.lower()}",
        resource_type="recovery_case",
        resource_id=case_id,
        organization_id=case.organization_id,
        project_id=case.project_id,
        user_id=actor[5:] if actor.startswith("user:") else None,
        metadata={"from": before, "to": target, "reason": reason[:300]},
    )
    if run_id:
        boom.emit(
            session,
            run_id,
            "RECOVERY_STATE_CHANGED",
            actor=actor,
            task_id=task_id,
            payload={"case_id": case_id, "from": before, "to": target, "reason": reason[:300]},
        )
    session.flush()
    session.expire(case)
    refreshed = session.get(RecoveryCase, case_id, populate_existing=True)
    assert refreshed is not None
    return refreshed


def _assert_verified(session: Session, case_id: str) -> None:
    """VERIFIED needs an attempt whose independent verification run completed with gate PASS on its revision."""
    attempt = session.execute(
        select(RecoveryAttempt)
        .where(RecoveryAttempt.case_id == case_id)
        .order_by(RecoveryAttempt.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    q = (
        session.get(QualityRun, attempt.verification_quality_run_id)
        if attempt and attempt.verification_quality_run_id
        else None
    )
    if not (
        attempt
        and attempt.outcome == "VERIFIED"
        and q
        and q.status == "completed"
        and q.gate_outcome == "PASS"
        and q.revision_sha256 == attempt.repaired_revision_sha256
    ):
        raise RecoveryError("VERIFICATION_REQUIRED", "A case can only be VERIFIED by a successful verification run.")


def initial_event(session: Session, case: RecoveryCase, actor: str) -> None:
    session.add(
        RecoveryCaseEvent(
            case_id=case.id,
            project_id=case.project_id,
            seq=1,
            from_state=None,
            to_state="CREATED",
            actor=actor,
            reason="case created",
            details={"origin": case.origin},
            created_at=_now(),
        )
    )


# ── creation ─────────────────────────────────────────────────────────────────


def effective_policy(db: Session, project_id: str) -> tuple[dict[str, Any], str]:
    rec = db.execute(
        select(RecoveryPolicyRecord)
        .where(RecoveryPolicyRecord.project_id == project_id)
        .order_by(RecoveryPolicyRecord.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    pol = rpolicy.parse(rec.document if rec else None)
    return pol.view(), f"project-{rec.version}" if rec else pol.version


def finding_dict(f: QualityFinding) -> dict[str, Any]:
    return qg.finding_view(f)


def create_case(
    db: Session,
    registry: Any,
    *,
    project_id: str,
    organization_id: str,
    actor_id: str,
    origin: str,
    description: str,
    base_ws: SandboxWorkspace,
    snapshot_id: str,
    quality_run_id: str | None,
    findings: list[QualityFinding],
    check_ids: list[str],
    reported_category: str | None = None,
    extra_paths: list[str] | None = None,
) -> RecoveryCase:
    pol, version = effective_policy(db, project_id)
    severities = [f.severity for f in findings]
    case = RecoveryCase(
        organization_id=organization_id,
        project_id=project_id,
        state="CREATED",
        state_version=0,
        origin=origin,
        quality_run_id=quality_run_id,
        target_finding_ids=[f.id for f in findings],
        target_check_ids=check_ids,
        target_fingerprints=[f.fingerprint for f in findings],
        category=reported_category or "UNKNOWN",
        severity=next((s for s in ("critical", "high", "medium", "low", "info") if s in severities), "medium"),
        description=description,
        snapshot_id=snapshot_id,
        base_workspace_id=base_ws.id,
        base_revision_sha256=base_ws.revision_sha256,
        current_revision_sha256=base_ws.revision_sha256,
        policy={**pol, "extra_paths": extra_paths or []},
        policy_version=version,
        classification={},
        diagnosis={},
        created_by=actor_id,
        proposals_generated=0,
    )
    db.add(case)
    db.flush()
    initial_event(db, case, f"user:{actor_id}")
    audit.record(
        db,
        action="recovery.case.created",
        resource_type="recovery_case",
        resource_id=case.id,
        organization_id=organization_id,
        project_id=project_id,
        user_id=actor_id,
        metadata={"origin": origin, "quality_run_id": quality_run_id, "targets": len(findings)},
    )
    db.commit()
    run, _ = boom.create_run(
        db,
        registry,
        project_id=project_id,
        organization_id=organization_id,
        workflow_type=ANALYSIS,
        run_input={"case_id": case.id},
        actor_id=actor_id,
        idempotency_key=f"recovery-analysis:{case.id}",
    )
    db.execute(update(RecoveryCase).where(RecoveryCase.id == case.id).values(analysis_run_id=run.id))
    db.commit()
    db.refresh(case)
    return case


def case_from_quality(
    db: Session,
    registry: Any,
    *,
    project_id: str,
    organization_id: str,
    actor_id: str,
    quality_run_id: str,
    finding_ids: list[str],
    check_ids: list[str],
    description: str | None,
) -> RecoveryCase:
    q = db.get(QualityRun, quality_run_id)
    if q is None or q.project_id != project_id or q.organization_id != organization_id:
        raise RecoveryError("QUALITY_RUN_NOT_FOUND", "Quality run not found in this project.", 404)
    if q.status != "completed":
        raise RecoveryError("QUALITY_RUN_NOT_COMPLETED", "Recovery starts from a completed quality run.")
    findings = []
    for fid in finding_ids:
        f = db.get(QualityFinding, fid)
        if f is None or f.quality_run_id != q.id:
            raise RecoveryError("FINDING_NOT_FOUND", f"Finding {fid} is not part of this quality run.", 404)
        findings.append(f)
    known = {c.check_id for c in db.execute(select(QualityCheck).where(QualityCheck.quality_run_id == q.id)).scalars()}
    for cid in check_ids:
        if cid not in known:
            raise RecoveryError("CHECK_NOT_FOUND", f"Check {cid} is not part of this quality run.", 404)
    base_ws = baseline.from_quality_run(db, q, actor_id)
    text = description or "; ".join(f"{f.check_id}: {f.title}" for f in findings) or f"checks: {check_ids}"
    return create_case(
        db,
        registry,
        project_id=project_id,
        organization_id=organization_id,
        actor_id=actor_id,
        origin="quality",
        description=text,
        base_ws=base_ws,
        snapshot_id=q.snapshot_id,
        quality_run_id=q.id,
        findings=findings,
        check_ids=check_ids,
    )


def manual_case(
    db: Session, registry: Any, *, project_id: str, organization_id: str, actor_id: str, req: Any
) -> RecoveryCase:
    baseline_run = None
    try:
        base_ws, identity = qsource.create_verification_workspace(
            db,
            organization_id=organization_id,
            project_id=project_id,
            snapshot_id=req.snapshot_id,
            workspace_id=req.workspace_id,
            workspace_revision=req.workspace_revision,
            actor_id=actor_id,
        )
    except qsource.InputError as exc:
        raise RecoveryError(exc.code, exc.message, exc.status) from None
    if req.baseline_run_id:
        baseline_run = db.get(QualityRun, req.baseline_run_id)
        if baseline_run is None or baseline_run.project_id != project_id or baseline_run.status != "completed":
            raise RecoveryError("BASELINE_NOT_FOUND", "Baseline quality run not found or not completed.", 404)
        if baseline_run.revision_sha256 != base_ws.revision_sha256:
            raise RecoveryError("BASELINE_MISMATCH", "The baseline run verified a different revision.")
    paths = []
    for p in req.paths:
        try:
            paths.append(patches.checked_path(p))
        except patches.PatchError as exc:
            raise RecoveryError(exc.code, exc.message, 422) from None
    return create_case(
        db,
        registry,
        project_id=project_id,
        organization_id=organization_id,
        actor_id=actor_id,
        origin="manual",
        description=req.description,
        base_ws=base_ws,
        snapshot_id=identity["snapshot_id"],
        quality_run_id=baseline_run.id if baseline_run else None,
        findings=[],
        check_ids=[],
        reported_category=req.category,
        extra_paths=paths,
    )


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

    def _case(self, ctx: TaskContext) -> RecoveryCase:
        case = ctx.db.get(RecoveryCase, str(ctx.run_input.get("case_id", "")), populate_existing=True)
        if case is None or case.project_id != ctx.project_id or case.organization_id != ctx.organization_id:
            raise TaskFailure("CASE_NOT_FOUND", "The recovery case is missing.", retryable=False)
        return case

    def _move(
        self,
        ctx: TaskContext,
        case_id: str,
        target: str,
        reason: str,
        *,
        details: dict[str, Any] | None = None,
        expected: str | None = None,
        **changes: Any,
    ) -> None:
        def write(session: Session) -> None:
            transition(
                session,
                case_id,
                target,
                actor="recovery",
                reason=reason,
                details=details,
                expected=expected,
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                **changes,
            )

        try:
            _fenced(ctx, self.session_factory, write)
        except StaleState:
            raise TaskCancelled() from None  # someone else (cancel, a newer step) moved the case first

    def _halt(
        self,
        ctx: TaskContext,
        case_id: str,
        target: str,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> TaskOutcome:
        self._move(
            ctx,
            case_id,
            target,
            message,
            details={"code": code, **(details or {})},
            failure_code=code,
            failure_message=message[:2000],
            **_completion(target),
        )
        return TaskOutcome.succeeded(halted=True, state=target, code=code)

    def _write(self, ctx: TaskContext, fn: Callable[[Session], Any]) -> Any:
        return _fenced(ctx, self.session_factory, fn)

    def _artifact(
        self,
        session: Session,
        ctx: TaskContext,
        case: RecoveryCase,
        kind: str,
        name: str,
        doc: Any,
        media: str = "application/json",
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
            metadata={"case_id": case.id, "recovery_version": RECOVERY_VERSION},
            created_by=case.created_by,
        )

    def _link(self, ctx: TaskContext) -> RecoveryLink | None:
        return ctx.db.execute(
            select(RecoveryLink).where(RecoveryLink.run_id == ctx.run_id, RecoveryLink.task_key == ctx.task_key)
        ).scalar_one_or_none()

    def _record_link(self, ctx: TaskContext, case: RecoveryCase, kind: str, child_id: str, child_run_id: str) -> None:
        def write(session: Session) -> None:
            if session.execute(
                select(RecoveryLink.id).where(RecoveryLink.run_id == ctx.run_id, RecoveryLink.task_key == ctx.task_key)
            ).first():
                return
            session.add(
                RecoveryLink(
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
                "RECOVERY_CHILD_STARTED",
                actor="recovery",
                task_id=ctx.task_id,
                payload={"case_id": case.id, "kind": kind, "child_id": child_id, "child_run_id": child_run_id},
            )

        self._write(ctx, write)

    def _wait(self, child_run_id: str) -> None:
        db = self.session_factory()
        try:
            done = _child_settled(db, child_run_id)
        finally:
            db.close()
        if not done:
            raise TaskSuspended("waiting for a child run", lambda s: not _child_settled(s, child_run_id))


def _completion(target: str) -> dict[str, Any]:
    return {"completed_at": _now()} if target in ("FAILED", "REJECTED", "CANCELLED") else {}


def _child_settled(db: Session, child_run_id: str) -> bool:
    run = db.get(WorkflowRun, child_run_id, populate_existing=True)
    if run is None or run.status in states.RUN_TERMINAL:
        return True
    job = db.execute(select(SandboxJob).where(SandboxJob.run_id == child_run_id)).scalar_one_or_none()
    return job is not None and job.status in TERMINAL_JOB_STATES and run.status != states.RUN_RUNNING


def load_context(db: Session, case: RecoveryCase) -> dict[str, Any]:
    row = artifacts.get_for_project(db, case.project_id, case.context_artifact_id or "")
    if row is None:
        raise TaskFailure("CONTEXT_MISSING", "The recovery context is missing.", retryable=False)
    try:
        return json.loads(artifacts.read(db, row).data)
    except artifacts.ArtifactIntegrityError:
        raise TaskFailure(
            "CONTEXT_INTEGRITY_FAILED", "The recovery context failed verification.", retryable=False
        ) from None


def base_view(db: Session, case: RecoveryCase) -> qsource.SourceView:
    try:
        return qsource.load(db, case.base_workspace_id, case.base_revision_sha256)
    except qsource.InputError as exc:
        raise RecoveryError("BASELINE_INTEGRITY_FAILED", exc.message) from None


def llm_tokens_used(db: Session, case_id: str) -> int:
    run_ids = [
        r
        for (r,) in db.execute(
            select(RecoveryLink.child_run_id).where(RecoveryLink.case_id == case_id, RecoveryLink.child_kind == "agent")
        ).all()
    ]
    if not run_ids:
        return 0
    total = 0
    for e in db.execute(select(UsageLedgerEntry).where(UsageLedgerEntry.run_id.in_(run_ids))).scalars():
        total += (e.input_tokens or e.reserved_input_tokens or 0) + (e.output_tokens or e.reserved_output_tokens or 0)
    return total


class InitHandler(_Handler):
    task_type = "recovery.init"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state != "CREATED":
            ctx.db.rollback()
            return TaskOutcome.succeeded(cached=True, state=case.state)
        try:
            view = base_view(ctx.db, case)
        except RecoveryError as exc:
            ctx.db.rollback()
            return self._halt(ctx, case.id, "FAILED", exc.code, exc.message)
        ctx.db.rollback()
        self._move(
            ctx, case.id, "ANALYZING", "baseline verified", details={"files": len(view.files)}, expected="CREATED"
        )
        return TaskOutcome.succeeded(files=len(view.files))


class ContextHandler(_Handler):
    task_type = "recovery.context"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state in HALTED or case.context_artifact_id:
            ctx.db.rollback()
            return TaskOutcome.succeeded(cached=True)
        db = ctx.db
        targets = [
            finding_dict(f)
            for f in db.execute(
                select(QualityFinding).where(QualityFinding.id.in_(case.target_finding_ids or [""]))
            ).scalars()
        ]
        checks = [
            qg.check_view(c)
            for c in db.execute(
                select(QualityCheck).where(
                    QualityCheck.quality_run_id == (case.quality_run_id or ""),
                    QualityCheck.check_id.in_(case.target_check_ids or [""]),
                )
            ).scalars()
        ]
        previous = [
            {"proposal_revision": p.revision, "status": p.status, "risk": p.risk, "files": [f["path"] for f in p.files]}
            for p in db.execute(select(RecoveryProposal).where(RecoveryProposal.case_id == case.id)).scalars()
        ]
        try:
            view = base_view(db, case)
        except RecoveryError as exc:
            db.rollback()
            return self._halt(ctx, case.id, "FAILED", exc.code, exc.message)
        doc = context.gather(
            view,
            targets,
            checks,
            extra_paths=list(case.policy.get("extra_paths") or []),
            previous_attempts=previous,
            description=case.description,
        )
        doc["case_id"] = case.id
        db.rollback()

        def write(session: Session) -> str:
            row = session.get(RecoveryCase, case.id, populate_existing=True)
            assert row is not None
            art = self._artifact(session, ctx, row, "recovery_context", f"recovery-context-{case.id[:8]}.json", doc)
            row.context_artifact_id = art.id
            return str(art.id)

        return TaskOutcome.succeeded(context_artifact_id=self._write(ctx, write), scope=len(doc["scope"]))


class ClassifyHandler(_Handler):
    task_type = "recovery.classify"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state in HALTED:
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True)
        doc = load_context(ctx.db, case)
        reported = case.category if case.origin == "manual" and case.category != "UNKNOWN" else None
        result = classify.classify(doc["targets"], doc["checks"], reported_category=reported)
        ctx.db.rollback()

        def write(session: Session) -> None:
            row = session.get(RecoveryCase, case.id, populate_existing=True)
            assert row is not None
            row.classification, row.category, row.severity = result, result["category"], result["severity"]
            boom.emit(
                session,
                ctx.run_id,
                "RECOVERY_CLASSIFIED",
                actor="recovery",
                task_id=ctx.task_id,
                payload={
                    "case_id": case.id,
                    "category": result["category"],
                    "verified": result["verified"],
                    "source_repairable": result["source_repairable"],
                },
            )

        self._write(ctx, write)
        return TaskOutcome.succeeded(category=result["category"])


def _agent_registry(registry: Any) -> Any:
    return registry.get_handler("agent.execute", 1).agents


class _AgentStep(_Handler):
    """A step that may run one child agent execution and wait for it."""

    def _agent_output(
        self, ctx: TaskContext, case: RecoveryCase, agent: tuple[str, int], agent_input: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str | None, str]:
        """(output or None, execution id, note). Suspends while the child runs."""
        link = self._link(ctx)
        if link is None:
            definition = _agent_registry(self.registry).get(*agent)
            used = llm_tokens_used(ctx.db, case.id)
            cap = int(case.policy.get("max_llm_tokens_per_case", 0))
            if cap <= 0 or used + definition.max_total_tokens > cap:
                ctx.db.rollback()
                return None, None, f"LLM budget for the case does not allow {definition.ref} ({used}/{cap} tokens)"
            ctx.db.rollback()
            db = self.session_factory()
            try:
                run, _ = boom.create_run(
                    db,
                    self.registry,
                    project_id=case.project_id,
                    organization_id=case.organization_id,
                    workflow_type=AGENT_WORKFLOW,
                    run_input=execution_input(agent[0], agent[1], agent_input, [], None),
                    actor_id=case.created_by,
                    idempotency_key=f"recovery:{ctx.run_id}:{ctx.task_key}",
                )
                execution = ensure_execution(db, run)
                execution_id, child_run_id = execution.id, run.id
            finally:
                db.close()
            self._record_link(ctx, case, "agent", execution_id, child_run_id)
            self._wait(child_run_id)
        else:
            execution_id, child_run_id = link.child_id, link.child_run_id
            ctx.db.rollback()
            self._wait(child_run_id)
        db = self.session_factory()
        try:
            ex = db.get(AgentExecution, execution_id)
            if ex is None or ex.status != "succeeded" or not ex.output:
                code = ex.error_code if ex else "EXECUTION_MISSING"
                return None, execution_id, f"{agent[0]} did not produce a valid result ({code})"
            return dict(ex.output), execution_id, "ok"
        finally:
            db.close()


class DiagnoseHandler(_AgentStep):
    task_type = "recovery.diagnose"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state in HALTED:
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True)
        if case.state == "DIAGNOSED":
            ctx.db.rollback()
            return TaskOutcome.succeeded(cached=True)
        doc = load_context(ctx.db, case)
        d = diagnosis.deterministic(case.classification, doc, case.policy)
        note = "deterministic"
        if d["needs_hypotheses"]:
            output, execution_id, note = self._agent_output(ctx, case, ROOT_CAUSE_AGENT, {"case_id": case.id})
            d = diagnosis.merge_hypotheses(d, output, agent_ref="root_cause_analyst@1", execution_id=execution_id)
            if output is None:
                d["unknowns"].append(note)
        else:
            ctx.db.rollback()
        review = case.policy.get("human_review_on", [])
        target, why = "DIAGNOSED", "diagnosis recorded"
        if d["repairability"] != "repairable":
            target, why = (
                "NEEDS_HUMAN_REVIEW",
                f"not repairable by a source patch: {d['repairability']} (recommended: {d['recommended_action']})",
            )
        elif (
            "low_confidence" in review
            and d["probable_root_cause"]["confidence"] == "low"
            and d["probable_root_cause"]["basis"] != "tool_result"
            and not d["hypotheses"]
        ):
            target, why = "NEEDS_HUMAN_REVIEW", "insufficient evidence for a root cause"
        self._move(
            ctx,
            case.id,
            target,
            why,
            details={"repairability": d["repairability"], "note": note[:200]},
            diagnosis=d,
            **({"failure_code": "NEEDS_HUMAN_REVIEW"} if target != "DIAGNOSED" else {}),
        )
        return TaskOutcome.succeeded(state=target)


class ProposeHandler(_AgentStep):
    task_type = "recovery.propose"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        if case.state not in ("DIAGNOSED", "ANALYZING"):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        if not case.diagnosis or case.diagnosis.get("repairability") != "repairable":
            ctx.db.rollback()
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "NOT_REPAIRABLE",
                "The diagnosis does not support an automated repair.",
            )
        if case.proposals_generated >= int(case.policy["max_repair_attempts"]):
            ctx.db.rollback()
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "ATTEMPT_LIMIT",
                f"The policy allows {case.policy['max_repair_attempts']} proposals per case.",
            )
        doc = load_context(ctx.db, case)
        view = base_view(ctx.db, case)
        generated = None if self._link(ctx) else repairs.generate(doc["targets"], lambda p: view.texts.get(p, ""))
        if generated is not None:
            edits, source = generated
            explanation: dict[str, Any] = {
                "summary": "Deterministic repair: " + source.split(":", 1)[1],
                "expected_outcome": "The targeted findings disappear when the check re-runs.",
                "side_effects": [],
                "generated_by": source,
            }
            ctx.db.rollback()
        else:
            output, execution_id, note = self._agent_output(ctx, case, PLANNER_AGENT, {"case_id": case.id})
            if output is None:
                return self._halt(ctx, case.id, "NEEDS_HUMAN_REVIEW", "NO_PROPOSAL", note)
            edits = output.get("edits") or []
            source = f"agent:{execution_id}"
            explanation = {
                "summary": output.get("summary"),
                "expected_outcome": output.get("expected_outcome"),
                "side_effects": output.get("side_effects", []),
                "verification_notes": output.get("verification_notes"),
                "generated_by": source,
                "ai_generated": True,
            }

        def write(session: Session) -> str:
            row = session.get(RecoveryCase, case.id, populate_existing=True)
            assert row is not None
            art = self._artifact(
                session,
                ctx,
                row,
                "recovery_draft",
                f"recovery-draft-{case.id[:8]}.json",
                {"edits": edits, "explanation": explanation, "generated_by": source},
            )
            return str(art.id)

        return TaskOutcome.succeeded(draft_artifact_id=self._write(ctx, write), generated_by=source)


class ValidateHandler(_Handler):
    task_type = "recovery.validate"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        draft_id = (ctx.dependency_results.get("propose") or {}).get("draft_artifact_id")
        if case.state not in ("DIAGNOSED", "ANALYZING") or not draft_id:
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        row = artifacts.get_for_project(ctx.db, case.project_id, draft_id)
        if row is None:
            raise TaskFailure("DRAFT_MISSING", "The proposal draft is missing.", retryable=False)
        draft = json.loads(artifacts.read(ctx.db, row).data)
        doc = load_context(ctx.db, case)
        view = base_view(ctx.db, case)
        pol = case.policy
        base_files = {f.path: f.sha256 for f in view.files if f.content_status == "stored" and f.sha256}
        blobs = BlobStore(case.organization_id, case.project_id)
        scope = set(doc["scope"])

        def read(path: str) -> bytes:
            try:
                return blobs.get(base_files[path], get_settings().pi_max_file_bytes * 2)
            except ImportFailure as exc:
                raise patches.PatchError(exc.code, exc.message) from None

        revision = case.proposals_generated + 1
        q = ctx.db.get(QualityRun, case.quality_run_id) if case.quality_run_id else None
        ctx.db.rollback()
        try:
            outside = [e.get("path") for e in draft["edits"] if e.get("path") not in scope]
            if outside:
                raise patches.PatchError("UNEXPECTED_FILE", f"Files outside the case scope: {outside[:5]}")
            built = patches.build(
                base_files,
                read,
                case.base_revision_sha256,
                draft["edits"],
                patches.Limits(
                    int(pol["max_files_changed"]), int(pol["max_patch_bytes"]), int(pol["max_changed_lines"])
                ),
            )
            harness.command(built["patch"])  # must fit the sandbox argument limits
        except (patches.PatchError, ValueError) as exc:
            code = exc.code if isinstance(exc, patches.PatchError) else "PATCH_TOO_LARGE"
            message = exc.message if isinstance(exc, patches.PatchError) else str(exc)
            self._write(
                ctx,
                lambda s: s.execute(
                    update(RecoveryCase).where(RecoveryCase.id == case.id).values(proposals_generated=revision)
                ),
            )
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                f"INVALID_PROPOSAL_{code}",
                message,
                details={"generated_by": draft["generated_by"]},
            )
        texts = {f["path"]: view.texts.get(f["path"], "") for f in built["patch"]["files"]}
        evaluation = risk.evaluate(built["patch"], case.category, texts)
        profile_key = (
            f"{q.profile_id}@{q.profile_version}"
            if q and pol["quality_profile"] == "baseline"
            else f"{pol['quality_profile'] if pol['quality_profile'] != 'baseline' else 'standard'}@1"
        )
        doc_p = proposals.assemble(
            case_id=case.id,
            revision=revision,
            generated_by=draft["generated_by"],
            built=built,
            risk=evaluation,
            explanation=draft["explanation"],
            apply=proposals.apply_plan(built["patch"], pol),
            verify=proposals.verification_plan(
                profile_key=profile_key,
                expected_revision=built["expected_revision_sha256"],
                baseline_run_id=case.quality_run_id,
                target_fingerprints=list(case.target_fingerprints or []),
                policy=pol,
            ),
        )
        diffs = {
            f["path"]: patches.unified_diff(
                f["path"],
                read(f["path"]) if f["op"] != "create" else None,
                patches.apply_files({f["path"]: read(f["path"])} if f["op"] != "create" else {}, {"files": [f]})[
                    f["path"]
                ],
            )
            for f in built["patch"]["files"]
        }
        status = (
            "prohibited"
            if evaluation["risk"] == "PROHIBITED"
            else ("blocked" if evaluation["risk"] not in pol["allowed_risk_levels"] else "ready")
        )

        def write(session: Session) -> str:
            row = session.get(RecoveryCase, case.id, populate_existing=True)
            assert row is not None
            art = self._artifact(
                session,
                ctx,
                row,
                "recovery_proposal",
                f"recovery-proposal-{case.id[:8]}-r{revision}.json",
                {**doc_p, "patch": built["patch"], "diffs": diffs},
            )
            for old in session.execute(
                select(RecoveryProposal).where(
                    RecoveryProposal.case_id == case.id, RecoveryProposal.status.in_(("ready", "approved"))
                )
            ).scalars():
                old.status = "superseded"
                invalidate_approvals(session, old.id, "superseded by a newer proposal revision")
            p = RecoveryProposal(
                case_id=case.id,
                project_id=case.project_id,
                revision=revision,
                status=status,
                generated_by=draft["generated_by"][:80],
                base_revision_sha256=case.base_revision_sha256,
                expected_revision_sha256=built["expected_revision_sha256"],
                files=doc_p["files"],
                patch=built["patch"],
                patch_sha256=built["patch_sha256"],
                risk=evaluation["risk"],
                risk_reasons=doc_p["risk_reasons"],
                explanation=doc_p["explanation"],
                apply_plan=doc_p["apply_plan"],
                verification_plan=doc_p["verification_plan"],
                proposal_sha256=doc_p["proposal_sha256"],
                artifact_id=art.id,
                created_at=_now(),
            )
            session.add(p)
            session.flush()
            row.proposals_generated, row.current_proposal_id = revision, p.id
            return str(p.id)

        proposal_id = self._write(ctx, write)
        if status == "prohibited":
            return self._halt(
                ctx,
                case.id,
                "REJECTED",
                "PROHIBITED_REPAIR",
                "The proposal is prohibited by the recovery policy: " + "; ".join(evaluation["prohibited"][:5]),
                details={"proposal_id": proposal_id},
            )
        if status == "blocked":
            return self._halt(
                ctx,
                case.id,
                "NEEDS_HUMAN_REVIEW",
                "RISK_NOT_ALLOWED",
                f"Risk {evaluation['risk']} is not allowed by policy {case.policy_version}.",
                details={"proposal_id": proposal_id},
            )
        if case.state == "ANALYZING":
            self._move(ctx, case.id, "DIAGNOSED", "diagnosis reused for a new proposal")
        self._move(
            ctx,
            case.id,
            "PROPOSAL_READY",
            f"proposal r{revision} ready (risk {evaluation['risk']})",
            details={"proposal_id": proposal_id, "proposal_sha256": doc_p["proposal_sha256"]},
        )
        return TaskOutcome.succeeded(proposal_id=proposal_id, risk=evaluation["risk"])


def invalidate_approvals(session: Session, proposal_id: str, reason: str) -> int:
    rows = session.execute(
        update(RecoveryApproval)
        .where(
            RecoveryApproval.proposal_id == proposal_id,
            RecoveryApproval.decision == "approved",
            RecoveryApproval.invalidated_at.is_(None),
        )
        .values(invalidated_at=_now(), invalidation_reason=reason[:300])
    )
    return int(rows.rowcount or 0)


def proposal_view(p: RecoveryProposal, *, full: bool = False) -> dict[str, Any]:
    v = {
        "id": p.id,
        "case_id": p.case_id,
        "revision": p.revision,
        "status": p.status,
        "generated_by": p.generated_by,
        "base_revision_sha256": p.base_revision_sha256,
        "expected_revision_sha256": p.expected_revision_sha256,
        "files": p.files,
        "patch_sha256": p.patch_sha256,
        "risk": p.risk,
        "risk_reasons": p.risk_reasons,
        "explanation": p.explanation,
        "apply_plan": p.apply_plan,
        "verification_plan": p.verification_plan,
        "proposal_sha256": p.proposal_sha256,
        "artifact_id": p.artifact_id,
        "created_at": p.created_at.isoformat(),
    }
    if full:
        v["patch"] = p.patch
    return v


def recompute_hash(p: RecoveryProposal) -> str:
    return proposals.proposal_hash(
        {
            "case_id": p.case_id,
            "revision": p.revision,
            "base_revision_sha256": p.base_revision_sha256,
            "expected_revision_sha256": p.expected_revision_sha256,
            "files": p.files,
            "patch_sha256": p.patch_sha256,
            "risk": p.risk,
            "apply_plan": p.apply_plan,
            "verification_plan": p.verification_plan,
        }
    )


class ReportHandler(_Handler):
    task_type = "recovery.report"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        attempt = ctx.db.execute(
            select(RecoveryAttempt).where(RecoveryAttempt.run_id == ctx.run_id)
        ).scalar_one_or_none()
        kind = "repair" if attempt else "analysis"
        ctx.db.rollback()

        def write(session: Session) -> dict[str, Any]:
            if (
                session.execute(
                    select(RecoveryReport.id).where(
                        RecoveryReport.case_id == case.id,
                        RecoveryReport.kind == kind,
                        RecoveryReport.attempt_id == (attempt.id if attempt else None),
                    )
                ).first()
                and kind == "repair"
            ):
                return {"cached": True}
            return store_report(session, case.id, kind, attempt.id if attempt else None, ctx=ctx)

        return TaskOutcome.succeeded(**self._write(ctx, write))


def report_document(session: Session, case_id: str, kind: str, attempt_id: str | None) -> dict[str, Any]:
    case = session.get(RecoveryCase, case_id, populate_existing=True)
    assert case is not None
    p = session.get(RecoveryProposal, case.current_proposal_id) if case.current_proposal_id else None
    attempt = session.get(RecoveryAttempt, attempt_id) if attempt_id else None
    if attempt is not None:
        p = session.get(RecoveryProposal, attempt.proposal_id)
    approvals = [
        approval_view(a)
        for a in session.execute(
            select(RecoveryApproval).where(RecoveryApproval.case_id == case_id).order_by(RecoveryApproval.created_at)
        ).scalars()
    ]
    return reports.build(
        case_view(case),
        proposal_view(p) if p else None,
        approvals,
        attempt_view(attempt) if attempt else None,
        events_of(session, case_id),
        kind,
    )


def store_report(
    session: Session, case_id: str, kind: str, attempt_id: str | None, ctx: TaskContext | None = None
) -> dict[str, Any]:
    case = session.get(RecoveryCase, case_id)
    assert case is not None
    doc = report_document(session, case_id, kind, attempt_id)
    out = {}
    for fmt, data, media in (
        ("json", canonical_bytes(doc), "application/json"),
        ("markdown", reports.markdown(doc).encode(), "text/markdown"),
    ):
        art = artifacts.register(
            session,
            organization_id=case.organization_id,
            project_id=case.project_id,
            artifact_type="recovery_report",
            name=f"recovery-report-{case_id[:8]}-{kind}.{'json' if fmt == 'json' else 'md'}",
            data=data,
            media_type=media,
            run_id=ctx.run_id if ctx else None,
            task_id=ctx.task_id if ctx else None,
            attempt_number=ctx.attempt_number if ctx else None,
            metadata={"case_id": case_id, "kind": kind, "state": case.state},
            created_by=case.created_by,
        )
        session.add(
            RecoveryReport(
                case_id=case_id,
                attempt_id=attempt_id,
                project_id=case.project_id,
                kind=kind,
                format=fmt,
                artifact_id=art.id,
                sha256=art.sha256,
                created_at=_now(),
            )
        )
        out[f"{fmt}_artifact_id"] = art.id
    session.flush()
    return out


def case_view(c: RecoveryCase) -> dict[str, Any]:
    return {
        "id": c.id,
        "state": c.state,
        "origin": c.origin,
        "quality_run_id": c.quality_run_id,
        "target_finding_ids": c.target_finding_ids,
        "target_check_ids": c.target_check_ids,
        "target_fingerprints": c.target_fingerprints,
        "category": c.category,
        "severity": c.severity,
        "description": c.description,
        "snapshot_id": c.snapshot_id,
        "base_workspace_id": c.base_workspace_id,
        "base_revision_sha256": c.base_revision_sha256,
        "current_revision_sha256": c.current_revision_sha256,
        "policy_version": c.policy_version,
        "classification": c.classification,
        "diagnosis": c.diagnosis,
        "current_proposal_id": c.current_proposal_id,
        "outcome": c.outcome,
        "failure_code": c.failure_code,
        "failure_message": c.failure_message,
        "proposals_generated": c.proposals_generated,
        "analysis_run_id": c.analysis_run_id,
        "created_by": c.created_by,
        "created_at": c.created_at.isoformat(),
        "completed_at": c.completed_at.isoformat() if c.completed_at else None,
    }


def attempt_view(a: RecoveryAttempt) -> dict[str, Any]:
    return {
        "id": a.id,
        "proposal_id": a.proposal_id,
        "approval_id": a.approval_id,
        "run_id": a.run_id,
        "status": a.status,
        "repair_workspace_id": a.repair_workspace_id,
        "apply_job_id": a.apply_job_id,
        "repaired_revision_sha256": a.repaired_revision_sha256,
        "verification_quality_run_id": a.verification_quality_run_id,
        "outcome": a.outcome,
        "comparison": a.comparison,
        "evidence": a.evidence,
        "rollback": a.rollback,
        "created_at": a.created_at.isoformat(),
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
    }


def approval_view(a: RecoveryApproval) -> dict[str, Any]:
    return {
        "id": a.id,
        "proposal_id": a.proposal_id,
        "decision": a.decision,
        "proposal_sha256": a.proposal_sha256,
        "acknowledged_high_risk": a.acknowledged_high_risk,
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
            "from_state": e.from_state,
            "to_state": e.to_state,
            "actor": e.actor,
            "reason": e.reason,
            "details": e.details,
            "created_at": e.created_at.isoformat(),
        }
        for e in session.execute(
            select(RecoveryCaseEvent).where(RecoveryCaseEvent.case_id == case_id).order_by(RecoveryCaseEvent.seq)
        ).scalars()
    ]


# ── repair workflow ──────────────────────────────────────────────────────────


class _RepairStep(_Handler):
    def _attempt(self, ctx: TaskContext) -> RecoveryAttempt:
        a = ctx.db.execute(select(RecoveryAttempt).where(RecoveryAttempt.run_id == ctx.run_id)).scalar_one_or_none()
        if a is None:
            raise TaskFailure("ATTEMPT_NOT_FOUND", "The recovery attempt is missing.", retryable=True)
        return a

    def _fail(self, ctx: TaskContext, case_id: str, attempt_id: str, code: str, message: str) -> TaskOutcome:
        self._write(
            ctx,
            lambda s: s.execute(
                update(RecoveryAttempt)
                .where(RecoveryAttempt.id == attempt_id)
                .values(status="failed", completed_at=_now())
            ),
        )
        return self._halt(ctx, case_id, "FAILED", code, message)


class AuthorizeHandler(_RepairStep):
    task_type = "recovery.authorize"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "APPROVED":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        p = ctx.db.get(RecoveryProposal, a.proposal_id)
        approval = ctx.db.get(RecoveryApproval, a.approval_id)
        problems = []
        if p is None or p.case_id != case.id:
            problems.append(("PROPOSAL_MISSING", "The approved proposal is missing."))
        else:
            if recompute_hash(p) != p.proposal_sha256 or sha256_hex(p.patch) != p.patch_sha256:
                problems.append(("PROPOSAL_TAMPERED", "The stored proposal no longer matches its hash."))
            if (
                approval is None
                or approval.decision != "approved"
                or approval.invalidated_at is not None
                or approval.proposal_sha256 != p.proposal_sha256
                or approval.proposal_id != p.id
            ):
                problems.append(("APPROVAL_MISMATCH", "No valid approval is bound to this exact proposal."))
            if p.status != "approved":
                problems.append(("PROPOSAL_NOT_APPROVED", f"The proposal is {p.status}."))
            if p.risk == "PROHIBITED":
                problems.append(("PROHIBITED_REPAIR", "Prohibited repairs are never applied."))
        try:
            base_view(ctx.db, case)
        except RecoveryError as exc:
            problems.append((exc.code, exc.message))
        ctx.db.rollback()
        if problems:
            return self._fail(ctx, case.id, a.id, problems[0][0], problems[0][1])
        self._move(
            ctx,
            case.id,
            "APPLYING",
            "approval verified; applying in the sandbox",
            expected="APPROVED",
            details={"proposal_sha256": p.proposal_sha256 if p else None},
        )
        return TaskOutcome.succeeded()


class PrepareHandler(_RepairStep):
    task_type = "recovery.prepare"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "APPLYING" or a.repair_workspace_id:
            ctx.db.rollback()
            return TaskOutcome.succeeded(cached=bool(a.repair_workspace_id), state=case.state)
        ctx.db.rollback()

        def write(session: Session) -> str:
            ws, _ = qsource.create_verification_workspace(
                session,
                organization_id=case.organization_id,
                project_id=case.project_id,
                snapshot_id=None,
                workspace_id=case.base_workspace_id,
                workspace_revision=case.base_revision_sha256,
                actor_id=case.created_by,
            )
            row = session.get(RecoveryAttempt, a.id, populate_existing=True)
            assert row is not None
            manifest = self._artifact(
                session,
                ctx,
                case,
                "recovery_base_manifest",
                f"recovery-base-{case.id[:8]}.json",
                baseline.manifest_document(session, ws),
            )
            row.repair_workspace_id = ws.id
            row.evidence = {**(row.evidence or {}), "base_manifest_artifact_id": manifest.id}
            return str(ws.id)

        try:
            ws_id = self._write(ctx, write)
        except qsource.InputError as exc:
            return self._fail(ctx, case.id, a.id, exc.code, exc.message)
        return TaskOutcome.succeeded(repair_workspace_id=ws_id)


class ApplyHandler(_RepairStep):
    task_type = "recovery.apply"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "APPLYING":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        link = self._link(ctx)
        if link is None:
            p = ctx.db.get(RecoveryProposal, a.proposal_id)
            assert p is not None
            command = harness.command(p.patch)
            plan = dict(p.apply_plan)
            ctx.db.rollback()
            if harness.command_sha256(p.patch) != plan["command_sha256"]:
                return self._fail(
                    ctx, case.id, a.id, "APPLY_PLAN_MISMATCH", "The command differs from the approved application plan."
                )
            req = sandbox.ExecutionRequest(
                workspace_id=str(a.repair_workspace_id),
                workspace_revision=case.base_revision_sha256,
                image=plan["image"],
                command=tuple(command),
                purpose="custom",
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
                    idempotency_key=f"recovery-apply:{a.id}",
                    approval_source=f"recovery:{case.id}:{p.proposal_sha256[:16]}",
                )
                job_id, job_run = job.id, job.run_id
            except (sandbox.SandboxError, workspaces.WorkspaceError) as exc:
                db.rollback()
                return self._fail(ctx, case.id, a.id, exc.code, exc.message)
            finally:
                db.close()
            self._record_link(ctx, case, "sandbox", job_id, job_run)
            self._write(
                ctx,
                lambda s: s.execute(
                    update(RecoveryAttempt).where(RecoveryAttempt.id == a.id).values(apply_job_id=job_id)
                ),
            )
            self._wait(job_run)
        else:
            ctx.db.rollback()
            self._wait(link.child_run_id)
        return TaskOutcome.succeeded()


class CaptureHandler(_RepairStep):
    task_type = "recovery.capture"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "APPLYING":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        db = ctx.db
        job = db.get(SandboxJob, a.apply_job_id or "")
        p = db.get(RecoveryProposal, a.proposal_id)
        assert p is not None
        if job is None or job.status != "completed" or job.exit_code != 0:
            code = job.failure_code if job else "JOB_MISSING"
            db.rollback()
            return self._fail(
                ctx,
                case.id,
                a.id,
                "APPLY_FAILED",
                f"The sandbox patch application did not complete ({code or (job.status if job else 'missing')}).",
            )
        files: dict[str, bytes] = {}
        evidence_ids = []
        for artifact_id in job.output_artifact_ids:
            row = artifacts.get_for_project(db, case.project_id, artifact_id)
            if row is None:
                continue
            try:
                files[str((row.metadata_json or {}).get("path"))] = artifacts.read(db, row).data
            except artifacts.ArtifactIntegrityError:
                db.rollback()
                return self._fail(
                    ctx, case.id, a.id, "ARTIFACT_INTEGRITY_FAILED", "A sandbox output failed integrity verification."
                )
            evidence_ids.append(artifact_id)
        db.rollback()
        try:
            rep = json.loads(files.get("repair/report.json", b"{}"))
        except ValueError:
            rep = {}
        if not rep.get("ok"):
            return self._fail(
                ctx,
                case.id,
                a.id,
                "APPLY_REJECTED",
                "The patch harness refused the patch: "
                + json.dumps([f for f in rep.get("files", []) if not f.get("ok")])[:500],
            )
        expected = {f["path"]: f for f in p.patch["files"]}
        produced = {k[len("repair/files/") :]: v for k, v in files.items() if k.startswith("repair/files/")}
        unexpected = sorted(set(produced) - {k for k, f in expected.items() if f["op"] != "delete"})
        if unexpected:
            return self._fail(ctx, case.id, a.id, "UNEXPECTED_OUTPUT", f"Unexpected files: {unexpected[:5]}")
        for path, f in expected.items():
            if f["op"] == "delete":
                continue
            data = produced.get(path)
            if data is None or patches._sha(data) != f["new_sha256"]:
                return self._fail(
                    ctx, case.id, a.id, "RESULT_MISMATCH", f"{path} does not match the approved content hash."
                )

        def write(session: Session) -> str:
            ws = session.get(SandboxWorkspace, a.repair_workspace_id)
            assert ws is not None
            if ws.revision_sha256 != case.base_revision_sha256:
                raise RecoveryError("REPAIR_WORKSPACE_CHANGED", "The repair workspace changed before capture.")
            for path, f in sorted(expected.items()):
                if f["op"] == "delete":
                    workspaces.delete_file(session, ws, path)
                else:
                    workspaces.write_file(session, ws, path, produced[path])
            if ws.revision_sha256 != p.expected_revision_sha256:
                raise RecoveryError("REVISION_MISMATCH", "The repaired revision differs from the approved one.")
            patch_doc = {
                "proposal_id": p.id,
                "proposal_sha256": p.proposal_sha256,
                "patch": p.patch,
                "base_revision_sha256": case.base_revision_sha256,
                "repaired_revision_sha256": ws.revision_sha256,
                "sandbox_job_id": job.id,
                "sandbox_spec_sha256": job.spec_sha256,
                "harness_report": rep,
            }
            art = self._artifact(session, ctx, case, "recovery_patch", f"recovery-patch-{case.id[:8]}.json", patch_doc)
            row = session.get(RecoveryAttempt, a.id, populate_existing=True)
            assert row is not None
            row.repaired_revision_sha256 = ws.revision_sha256
            row.evidence = {
                **(row.evidence or {}),
                "patch_artifact_id": art.id,
                "sandbox_output_ids": evidence_ids,
                "sandbox_spec_sha256": job.spec_sha256,
                "runtime_profile": job.runtime_profile,
            }
            transition(
                session,
                case.id,
                "APPLIED",
                actor="recovery",
                reason="patch applied in the sandbox; hashes verified",
                expected="APPLYING",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                details={"repaired_revision_sha256": ws.revision_sha256},
                current_revision_sha256=ws.revision_sha256,
            )
            return str(ws.revision_sha256)

        try:
            revision = self._write(ctx, write)
        except (RecoveryError, workspaces.WorkspaceError) as exc:
            return self._fail(ctx, case.id, a.id, exc.code, exc.message)
        except StaleState:
            raise TaskCancelled() from None
        return TaskOutcome.succeeded(repaired_revision_sha256=revision)


class VerifyHandler(_RepairStep):
    task_type = "recovery.verify"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state not in ("APPLIED", "VERIFYING"):
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        link = self._link(ctx)
        if link is None:
            p = ctx.db.get(RecoveryProposal, a.proposal_id)
            approval = ctx.db.get(RecoveryApproval, a.approval_id)
            assert p is not None and approval is not None
            vp = dict(p.verification_plan)
            profile_id, version = vp["profile_key"].split("@")
            ctx.db.rollback()
            delegation = {
                "source": f"recovery:{case.id}:{p.proposal_sha256[:16]}"[:120],
                "approved_by": approval.decided_by,
                "revision_sha256": a.repaired_revision_sha256,
                "profile_key": vp["profile_key"],
                "harness_sha256": vp["harness_sha256"],
                "proposal_sha256": p.proposal_sha256,
            }
            db = self.session_factory()
            try:
                q, _ = qg.create_quality_run(
                    db,
                    self.registry,
                    project_id=case.project_id,
                    organization_id=case.organization_id,
                    req=QualityRunRequest(
                        workspace_id=a.repair_workspace_id,
                        workspace_revision=a.repaired_revision_sha256,
                        profile=profile_id,
                        profile_version=int(version),
                    ),
                    actor_id=approval.decided_by,
                    idempotency_key=f"recovery-verify:{a.id}",
                    delegation=delegation,
                )
                qid, qrun = q.id, q.run_id
            except qsource.InputError as exc:
                db.rollback()
                return self._fail(ctx, case.id, a.id, exc.code, exc.message)
            finally:
                db.close()
            self._record_link(ctx, case, "quality", qid, qrun)

            def write(session: Session) -> None:
                session.execute(
                    update(RecoveryAttempt).where(RecoveryAttempt.id == a.id).values(verification_quality_run_id=qid)
                )
                transition(
                    session,
                    case.id,
                    "VERIFYING",
                    actor="recovery",
                    reason="Quality Guardian verification started",
                    expected="APPLIED",
                    run_id=ctx.run_id,
                    task_id=ctx.task_id,
                    details={"quality_run_id": qid},
                )

            try:
                self._write(ctx, write)
            except StaleState:
                raise TaskCancelled() from None
            self._wait(qrun)
        else:
            ctx.db.rollback()
            self._wait(link.child_run_id)
        return TaskOutcome.succeeded()


def _run_parts(db: Session, qid: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    q = db.get(QualityRun, qid)
    assert q is not None
    checks = [
        qg.check_view(c) for c in db.execute(select(QualityCheck).where(QualityCheck.quality_run_id == qid)).scalars()
    ]
    meta = {
        "id": q.id,
        "status": q.status,
        "profile_key": f"{q.profile_id}@{q.profile_version}",
        "guardian_version": q.guardian_version,
        "revision_sha256": q.revision_sha256,
        "gate_outcome": q.gate_outcome,
    }
    return meta, checks, qg.run_findings(db, qid)


class CompareHandler(_RepairStep):
    task_type = "recovery.compare"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "VERIFYING" or a.comparison:
            ctx.db.rollback()
            return TaskOutcome.succeeded(cached=bool(a.comparison), state=case.state)
        db = ctx.db
        p = db.get(RecoveryProposal, a.proposal_id)
        assert p is not None
        head_meta, head_checks, head_findings = _run_parts(db, a.verification_quality_run_id or "")
        if case.quality_run_id:
            base_meta, base_checks, base_findings = _run_parts(db, case.quality_run_id)
        else:
            base_meta, base_checks, base_findings = None, [], []
        cmp = compare.compare(
            patch=p.patch,
            base_meta=base_meta,
            head_meta=head_meta,
            base_checks=base_checks,
            head_checks=head_checks,
            base_findings=base_findings,
            head_findings=head_findings,
            target_ids=list(case.target_finding_ids or []),
        )
        gd = db.execute(
            select(QualityGateDecision)
            .where(QualityGateDecision.quality_run_id == head_meta["id"])
            .order_by(QualityGateDecision.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        cmp["head_gate"] = {
            "outcome": head_meta["gate_outcome"],
            "blocking_fingerprints": [
                b["fingerprint"] for b in ((gd.decision.get("blocking_findings") or []) if gd else [])
            ],
        }
        cmp["head_meta"] = head_meta
        db.rollback()

        def write(session: Session) -> None:
            art = self._artifact(session, ctx, case, "recovery_comparison", f"recovery-comparison-{a.id[:8]}.json", cmp)
            row = session.get(RecoveryAttempt, a.id, populate_existing=True)
            assert row is not None
            row.comparison = cmp
            row.evidence = {**(row.evidence or {}), "comparison_artifact_id": art.id}

        self._write(ctx, write)
        return TaskOutcome.succeeded(resolved=len(cmp["resolved"]), new=len(cmp["new"]))


class OutcomeHandler(_RepairStep):
    task_type = "recovery.outcome"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        if case.state != "VERIFYING":
            ctx.db.rollback()
            return TaskOutcome.succeeded(halted=True, state=case.state)
        cmp = dict(a.comparison or {})
        p = ctx.db.get(RecoveryProposal, a.proposal_id)
        assert p is not None
        result = compare.outcome(
            cmp,
            head_meta=cmp["head_meta"],
            expected_revision=p.expected_revision_sha256,
            blocking_fingerprints=set(cmp.get("head_gate", {}).get("blocking_fingerprints", [])),
        )
        ctx.db.rollback()
        target = OUTCOME_TO_STATE[result["outcome"]]

        def write(session: Session) -> None:
            row = session.get(RecoveryAttempt, a.id, populate_existing=True)
            assert row is not None
            row.outcome = result["outcome"]
            row.evidence = {**(row.evidence or {}), "outcome_reasons": result["reasons"]}
            session.flush()
            session.execute(update(RecoveryProposal).where(RecoveryProposal.id == p.id).values(status="applied"))
            transition(
                session,
                case.id,
                target,
                actor="recovery",
                reason=f"verification outcome {result['outcome']}: " + "; ".join(result["reasons"])[:400],
                expected="VERIFYING",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                details=result,
                outcome=result["outcome"],
                **({"completed_at": _now()} if target == "VERIFIED" else {}),
            )

        try:
            self._write(ctx, write)
        except StaleState:
            raise TaskCancelled() from None
        return TaskOutcome.succeeded(**result)


def rollback_attempt(
    session: Session, case_id: str, *, actor: str, reason: str, run_id: str | None = None, task_id: str | None = None
) -> dict[str, Any]:
    """Restores the repair workspace to the base revision (hash-verified). History is never deleted."""
    case = session.get(RecoveryCase, case_id, populate_existing=True)
    assert case is not None
    a = session.execute(
        select(RecoveryAttempt)
        .where(RecoveryAttempt.case_id == case_id, RecoveryAttempt.repaired_revision_sha256.is_not(None))
        .order_by(RecoveryAttempt.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if a is None or not a.repair_workspace_id:
        raise RecoveryError("NOTHING_TO_ROLL_BACK", "No applied repair exists for this case.")
    if a.rollback.get("done"):
        raise RecoveryError("ALREADY_ROLLED_BACK", "The repair was already rolled back.")
    p = session.get(RecoveryProposal, a.proposal_id)
    ws = session.get(SandboxWorkspace, a.repair_workspace_id)
    assert p is not None
    if ws is None:
        raise RecoveryError("ROLLBACK_FAILED", "The repair workspace no longer exists.")
    try:
        workspaces.ensure_usable(ws)
    except workspaces.WorkspaceError as exc:
        raise RecoveryError("ROLLBACK_FAILED", f"The repair workspace cannot be restored: {exc.message}") from None
    blobs = BlobStore(case.organization_id, case.project_id)
    for f in p.patch["files"]:
        if f["op"] == "create":
            workspaces.delete_file(session, ws, f["path"])
        else:
            try:
                data = blobs.get(f["base_sha256"], get_settings().pi_max_file_bytes * 2)
            except ImportFailure as exc:
                raise RecoveryError("ROLLBACK_FAILED", exc.message) from None
            workspaces.write_file(session, ws, f["path"], data)
    if ws.revision_sha256 != case.base_revision_sha256:
        raise RecoveryError("ROLLBACK_FAILED", "The restored workspace does not match the base revision hash.")
    record = {
        "done": True,
        "at": _now().isoformat(),
        "by": actor,
        "reason": reason[:500],
        "restored_revision_sha256": ws.revision_sha256,
        "verified": True,
        "repaired_revision_sha256": a.repaired_revision_sha256,
    }
    a.rollback = record
    transition(
        session,
        case_id,
        "ROLLED_BACK",
        actor=actor,
        reason=reason,
        details=record,
        run_id=run_id,
        task_id=task_id,
        current_revision_sha256=ws.revision_sha256,
        completed_at=_now(),
    )
    return record


class RollbackHandler(_RepairStep):
    task_type = "recovery.rollback"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case = self._case(ctx)
        auto = case.policy.get("rollback") == "automatic_on_failed_verification"
        if case.state != "FAILED" or not auto or case.current_revision_sha256 == case.base_revision_sha256:
            ctx.db.rollback()
            return TaskOutcome.succeeded(rolled_back=False, reason="not required or not permitted by policy")
        ctx.db.rollback()

        def write(session: Session) -> dict[str, Any]:
            return rollback_attempt(
                session,
                case.id,
                actor="policy:" + case.policy_version,
                reason="automatic rollback after failed verification (policy)",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
            )

        try:
            return TaskOutcome.succeeded(rolled_back=True, **self._write(ctx, write))
        except RecoveryError as exc:
            return TaskOutcome.succeeded(rolled_back=False, error=exc.code)
        except StaleState:
            raise TaskCancelled() from None


class CleanupHandler(_RepairStep):
    task_type = "recovery.cleanup"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        case, a = self._case(ctx), self._attempt(ctx)
        children = [
            link.child_run_id
            for link in ctx.db.execute(select(RecoveryLink).where(RecoveryLink.run_id == ctx.run_id)).scalars()
        ]
        ctx.db.rollback()
        db = self.session_factory()
        try:
            pending = [r for r in children if not _child_settled(db, r)]
            for r in pending:
                cancel_child(db, self.registry, r)
            still = [r for r in children if not _child_settled(db, r)]
            job = db.get(SandboxJob, a.apply_job_id or "")
            cleaned = job is None or job.cleanup_status != "failed"
        finally:
            db.close()
        if still:
            raise TaskFailure("CHILDREN_RUNNING", "Child runs are still finishing; retrying.", retryable=True)

        def write(session: Session) -> None:
            row = session.get(RecoveryAttempt, a.id, populate_existing=True)
            assert row is not None
            row.status = "completed" if row.status != "failed" else "failed"
            row.completed_at = row.completed_at or _now()
            row.evidence = {**(row.evidence or {}), "sandbox_cleanup": "done" if cleaned else "failed"}
            boom.emit(
                session,
                ctx.run_id,
                "RECOVERY_CLEANED",
                actor="recovery",
                task_id=ctx.task_id,
                payload={"case_id": case.id, "attempt_id": a.id, "sandbox_cleanup": cleaned},
            )

        self._write(ctx, write)
        return TaskOutcome.succeeded(cleaned=cleaned)


# ── children, cancellation, wake-ups ─────────────────────────────────────────


def cancel_child(db: Session, registry: Any, child_run_id: str) -> None:
    run = db.get(WorkflowRun, child_run_id)
    if run is None or run.status in states.RUN_TERMINAL:
        return
    if run.workflow_type == SANDBOX_WORKFLOW:
        job = db.execute(select(SandboxJob).where(SandboxJob.run_id == child_run_id)).scalar_one_or_none()
        if job is not None:
            cancel_job(db, registry, job.id, actor="system:recovery")
            return
    try:
        boom.cancel_run(db, registry, child_run_id, actor="system:recovery")
    except boom.InvalidRunState:
        db.rollback()
    if run.workflow_type == qg.WORKFLOW:
        q = qg.qrun_for_run(db, child_run_id)
        if q is not None and q.status not in ("completed", "failed", "cancelled"):
            q.status, q.failure_code, q.completed_at = "cancelled", "CANCELLED", _now()
            db.commit()


def cancel_case(db: Session, registry: Any, case_id: str, *, actor: str, reason: str) -> RecoveryCase:
    case = db.get(RecoveryCase, case_id)
    assert case is not None
    runs = [case.analysis_run_id] if case.analysis_run_id else []
    runs += [r for (r,) in db.execute(select(RecoveryAttempt.run_id).where(RecoveryAttempt.case_id == case_id))]
    runs += [r for (r,) in db.execute(select(RecoveryLink.run_id).where(RecoveryLink.case_id == case_id))]
    children = [r for (r,) in db.execute(select(RecoveryLink.child_run_id).where(RecoveryLink.case_id == case_id))]
    case = transition(db, case_id, "CANCELLED", actor=actor, reason=reason, completed_at=_now())
    for p in db.execute(
        select(RecoveryProposal).where(
            RecoveryProposal.case_id == case_id, RecoveryProposal.status.in_(("ready", "approved"))
        )
    ).scalars():
        invalidate_approvals(db, p.id, "case cancelled")
    db.commit()
    for r in sorted(set(runs)):
        run = db.get(WorkflowRun, r)
        if run is not None and run.status not in states.RUN_TERMINAL:
            try:
                boom.cancel_run(db, registry, r, actor=actor)
            except boom.InvalidRunState:
                db.rollback()
    for r in children:
        cancel_child(db, registry, r)
    db.expire_all()
    refreshed = db.get(RecoveryCase, case_id)
    assert refreshed is not None
    return refreshed


def wake(session_factory: Callable[[], Session], registry: Any, child_run_id: str) -> bool:
    db = session_factory()
    try:
        link = db.execute(select(RecoveryLink).where(RecoveryLink.child_run_id == child_run_id)).scalar_one_or_none()
        if link is None:
            return False
        return _release(db, registry, link)
    finally:
        db.close()


def _release(db: Session, registry: Any, link: RecoveryLink) -> bool:
    task = db.execute(select(Task).where(Task.run_id == link.run_id, Task.key == link.task_key)).scalar_one_or_none()
    if task is None or task.status != states.WAITING_APPROVAL or not _child_settled(db, link.child_run_id):
        return False
    try:
        boom.release_suspended(db, registry, link.run_id, task.id, actor="system:recovery")
        return True
    except boom.InvalidRunState:
        db.rollback()
        return False


def reconcile(session_factory: Callable[[], Session], registry: Any, project_id: str | None = None) -> dict[str, Any]:
    db = session_factory()
    woken = []
    try:
        stmt = select(RecoveryLink)
        if project_id:
            stmt = stmt.where(RecoveryLink.project_id == project_id)
        for link in list(db.execute(stmt).scalars()):
            if _release(db, registry, link):
                woken.append(f"{link.case_id}:{link.task_key}")
    finally:
        db.close()
    return {"woken": woken}


def _hook(session_factory: Callable[[], Session], registry: Any) -> Callable[[Session, Any], None]:
    def on_run_finished(db: Session, run: Any) -> None:
        if run.workflow_type not in (AGENT_WORKFLOW, SANDBOX_WORKFLOW, qg.WORKFLOW):
            return
        run_id = run.id

        def after_commit(_session: Session) -> None:
            try:
                wake(session_factory, registry, run_id)
            except Exception:  # noqa: BLE001 — recovery: POST /recovery/reconcile wakes anything missed
                logger.exception("recovery post-commit hook failed for run %s", run_id)

        event.listen(db, "after_commit", after_commit, once=True)

    return on_run_finished


def fake_patch_emulator(argv: list[str], inputs: dict[str, bytes]) -> Any:
    """
    Development/test runtime only (SANDBOX_BACKEND=fake, refused in production): emulates BuildSphere's OWN patch
    harness with the identical pure algorithm, so the workflow can be exercised end to end. Never project code.
    """
    patch = harness.patch_from_command(argv)
    if patch is None:
        return None
    results, ok, out = [], True, {}
    for f in patch["files"]:
        try:
            produced = patches.apply_files(inputs, {"files": [f]})
            data = produced[f["path"]]
            if data is not None:
                out[f"repair/files/{f['path']}"] = data
            results.append({"path": f["path"], "op": f["op"], "ok": True})
        except patches.PatchError as exc:
            ok = False
            results.append({"path": f["path"], "op": f["op"], "ok": False, "error": exc.message})
    out["repair/report.json"] = json.dumps({"status": "ran", "ok": ok, "files": results}).encode()
    return b"", b"", 0, out


def register(registry: Any, session_factory: Callable[[], Session]) -> None:
    handlers: list[_Handler] = [
        InitHandler(session_factory, registry),
        ContextHandler(session_factory, registry),
        ClassifyHandler(session_factory, registry),
        DiagnoseHandler(session_factory, registry),
        ProposeHandler(session_factory, registry),
        ValidateHandler(session_factory, registry),
        ReportHandler(session_factory, registry),
        AuthorizeHandler(session_factory, registry),
        PrepareHandler(session_factory, registry),
        ApplyHandler(session_factory, registry),
        CaptureHandler(session_factory, registry),
        VerifyHandler(session_factory, registry),
        CompareHandler(session_factory, registry),
        OutcomeHandler(session_factory, registry),
        RollbackHandler(session_factory, registry),
        CleanupHandler(session_factory, registry),
    ]
    for h in handlers:
        registry.register_handler(h)
    for wf in (analysis_workflow(), proposal_workflow(), repair_workflow()):
        registry.register_workflow(wf)
        registry.set_workflow_owner(wf.workflow_type, "recovery")
    registry.add_run_finished_hook(_hook(session_factory, registry))
    install_fake_runtime_support()


def install_fake_runtime_support() -> None:
    if get_settings().sandbox_backend != "fake":
        return
    from src.sandbox.fake_backend import STATE

    if fake_patch_emulator not in STATE.emulators:
        STATE.emulators.append(fake_patch_emulator)
