"""
Quality Guardian on Boom (Phase 7, ADR-016).

Workflow `quality_verification@1` (one Boom run per quality run):

    init ─> plan ─┬─> approval (gate) ─┬─> build ──────┐
                  │                    ├─> tests ──────┼─> performance ─┐
                  │                    ├─> lint ───────┤                │
                  │                    └─> migrations ─┤                │
                  ├─> dependencies ────────────────────┤                │
                  ├─> secrets / sast / api_contract ───┤                │
                  └─> architecture / accessibility ────┴────────────────┴─> evidence ─> gate ─> report ─> cleanup

- init re-verifies the frozen verification input (revision hash + every blob).
- plan resolves applicability and the exact sandbox requests; their hash is
  what an owner/admin approves (the approval gate waits, holding no worker).
- Execution families (build, tests, lint, migrations) submit Assembly Sandbox
  jobs (`sandbox_execution@1`, pre-approved for their exact spec by the plan
  approval), then SUSPEND (TaskSuspended: no worker held) until those jobs
  settle. A run-finished hook wakes them after the sandbox run's commit; the
  reconcile path wakes anything a crash left suspended.
- Static families analyze the frozen input in the task; nothing is executed.
- evidence computes finding lifecycle states; gate applies the deterministic
  gate; report stores JSON + Markdown artifacts; cleanup verifies sandbox
  cleanup and retires the verification workspace.

Check failures are DATA (check status), not task failures. Every write is
fenced (run lock + fencing token): a stale worker cannot record results.
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import delete, event, select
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
from src.intelligence.contracts import canonical_bytes, sha256_hex
from src.platform.artifacts import service as artifacts
from src.project_intel import analyzers
from src.project_intel.service import STATIC_LANGUAGES
from src.quality import (
    accessibility,
    api_contract,
    architecture_policy,
    gates,
    migrations,
    performance,
    planning,
    profiles,
    results,
    sast,
    secrets,
    source,
    vulns,
)
from src.quality import report as reports
from src.quality.contracts import GUARDIAN_VERSION, QualityRunRequest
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
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.models import TERMINAL_JOB_STATES, SandboxJob, SandboxWorkspace, SandboxWorkspaceFile
from src.sandbox.runtime import RuntimeUnavailable

from .project_intel import _fenced
from .sandbox import WORKFLOW as SANDBOX_WORKFLOW
from .sandbox import cancel_job, create_execution

logger = logging.getLogger("buildsphere.quality")
WORKFLOW = "quality_verification"
STATIC_FAMILIES = ("dependencies", "secrets", "sast", "api_contract", "architecture", "accessibility")
EXECUTION_FAMILIES = ("build", "tests", "lint", "migrations")
APPROVAL_SOURCE = "quality_plan:"


def quality_workflow() -> WorkflowDefinition:
    def t(
        key: str,
        after: tuple[tuple[str, Literal["succeeded", "completed"]], ...],
        *,
        attempts: int = 3,
        timeout: int = 600,
        total: int | None = None,
    ) -> TaskSpec:
        return TaskSpec(
            key,
            f"quality.{key}",
            depends_on=after,
            max_attempts=attempts,
            attempt_timeout_seconds=timeout,
            total_timeout_seconds=total or timeout * 3,
            retry_base_seconds=5.0,
            retry_cap_seconds=60.0,
        )

    ok: Literal["succeeded"] = "succeeded"
    done: Literal["completed"] = "completed"
    tasks = [
        t("init", (), attempts=5),
        t("plan", (("init", ok),)),
        TaskSpec("approval", "quality.approval", depends_on=(("plan", ok),)),
        *[t(f, (("approval", ok),), total=6 * 3600) for f in EXECUTION_FAMILIES],
        *[t(f, (("plan", ok),), timeout=900) for f in STATIC_FAMILIES],
        t("performance", (("build", done), ("tests", done))),
        t("evidence", tuple((f, done) for f in (*EXECUTION_FAMILIES, *STATIC_FAMILIES, "performance"))),
        t("gate", (("evidence", ok),)),
        t("report", (("gate", ok),)),
        t("cleanup", (("report", done),), attempts=8, timeout=300, total=3600),
    ]
    return WorkflowDefinition(WORKFLOW, 1, tuple(tasks), description="Quality Guardian verification")


# ── helpers ──────────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(UTC)


def qrun_for_run(db: Session, run_id: str) -> QualityRun | None:
    return db.execute(select(QualityRun).where(QualityRun.run_id == run_id)).scalar_one_or_none()


def latest_policy(db: Session, project_id: str, kind: str) -> QualityPolicy | None:
    return db.execute(
        select(QualityPolicy)
        .where(QualityPolicy.project_id == project_id, QualityPolicy.kind == kind)
        .order_by(QualityPolicy.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def sandbox_available() -> bool:
    try:
        sandbox.get_backend()
        return True
    except RuntimeUnavailable:
        return False


def static_analysis(view: source.SourceView) -> list[dict[str, Any]]:
    """Phase 5 analyzers over the frozen input (reused unchanged)."""
    out = []
    for f in view.files:
        if f.language in STATIC_LANGUAGES and f.category not in ("generated", "static_asset") and f.path in view.texts:
            out.append(analyzers.analyze_file(f.path, f.language, view.texts[f.path]))
    return out


def third_party_names(view: source.SourceView) -> set[str]:
    names = set()
    for p in vulns.resolve(view)["packages"]:
        names.add(p["name"].lower().replace("_", "-"))
        names.add(p["name"].split(".")[0].lower().replace("_", "-"))
    return names


def _job_settled(db: Session, job_id: str | None) -> bool:
    if not job_id:
        return True
    job = db.get(SandboxJob, job_id, populate_existing=True)
    if job is None or job.status in TERMINAL_JOB_STATES:
        return True
    run = db.get(WorkflowRun, job.run_id, populate_existing=True)
    return run is None or run.status in states.RUN_TERMINAL


def _emit(session: Session, ctx: TaskContext, event_type: str, payload: dict[str, Any]) -> None:
    boom.emit(session, ctx.run_id, event_type, actor="quality", task_id=ctx.task_id, payload=payload)


def create_quality_run(
    db: Session,
    registry: Any,
    *,
    project_id: str,
    organization_id: str,
    req: QualityRunRequest,
    actor_id: str | None,
    idempotency_key: str | None = None,
    delegation: dict[str, Any] | None = None,
) -> tuple[QualityRun, bool]:
    """
    Freezes the input, resolves the profile and creates the Boom run (asynchronous verification).
    `delegation` (Recovery Engine): an approval a person already gave for this exact verification (revision,
    profile, curated harness hashes); the plan is pre-approved only if it matches it exactly.
    """
    profile = profiles.get_profile(req.profile, req.profile_version)
    if idempotency_key:
        prior = db.execute(
            select(WorkflowRun).where(
                WorkflowRun.project_id == project_id, WorkflowRun.idempotency_key == idempotency_key
            )
        ).scalar_one_or_none()
        if prior is not None:
            existing = qrun_for_run(db, prior.id)
            if existing is not None:
                if prior.request_sha256 != boom.request_hash(WORKFLOW, 1, req.model_dump(mode="json"), None):
                    raise boom.RunConflict("This idempotency key was already used with a different request.")
                return existing, False
    if req.baseline_run_id:
        base = db.get(QualityRun, req.baseline_run_id)
        if base is None or base.project_id != project_id:
            raise source.InputError("BASELINE_NOT_FOUND", "Baseline quality run not found in this project.", 404)
    override = latest_policy(db, project_id, "profile_override")
    resolved = profiles.resolve(profile, override.document if override else None)
    if override:
        resolved["override_version"] = override.version
    ws, identity = source.create_verification_workspace(
        db,
        organization_id=organization_id,
        project_id=project_id,
        snapshot_id=req.snapshot_id,
        workspace_id=req.workspace_id,
        workspace_revision=req.workspace_revision,
        actor_id=actor_id,
    )
    identity["commit_sha"] = req.commit_sha or identity.get("commit_sha")
    ws_id, ws_revision = ws.id, ws.revision_sha256
    run, created = boom.create_run(
        db,
        registry,
        project_id=project_id,
        organization_id=organization_id,
        workflow_type=WORKFLOW,
        run_input=req.model_dump(mode="json"),
        actor_id=actor_id,
        idempotency_key=idempotency_key,
    )
    existing = qrun_for_run(db, run.id)
    if existing is not None:
        return existing, False
    s = get_settings()
    qrun = QualityRun(
        organization_id=organization_id,
        project_id=project_id,
        run_id=run.id,
        status="queued",
        profile_id=profile.profile_id,
        profile_version=profile.version,
        resolved_profile=resolved,
        guardian_version=GUARDIAN_VERSION,
        input_kind=identity["kind"],
        snapshot_id=identity["snapshot_id"],
        source_workspace_id=identity.get("source_workspace_id"),
        verification_workspace_id=ws_id,
        revision_sha256=ws_revision,
        input_identity={**identity, "verification_workspace_id": ws_id},
        commit_sha=identity.get("commit_sha"),
        baseline_run_id=req.baseline_run_id,
        plan={},
        requires_approval=False,
        approval_reasons=[],
        approval_delegation=delegation,
        environment={
            "sandbox_backend": s.sandbox_backend,
            "runtime_profile": "fake" if s.sandbox_backend == "fake" else s.sandbox_isolation,
            "oci_runtime": s.sandbox_oci_runtime if s.sandbox_backend == "docker" else None,
            "network": "none",
            "images": {k: v for k, v in s.sandbox_images.items() if k in (s.quality_base_image, s.quality_tool_image)},
            "advisory_database": "configured" if s.quality_advisory_db else "not configured",
            "guardian_version": GUARDIAN_VERSION,
        },
        resources={},
        created_by=actor_id,
    )
    db.add(qrun)
    boom.lock_run(db, run.id, _now())
    boom.emit(
        db,
        run.id,
        "QUALITY_RUN_REQUESTED",
        actor=f"user:{actor_id}" if actor_id else "system",
        payload={
            "quality_run_id": qrun.id,
            "profile": profile.key,
            "input": identity["kind"],
            "revision_sha256": ws_revision,
        },
    )
    db.commit()
    return qrun, created


# ── handlers ─────────────────────────────────────────────────────────────────


class _Handler:
    version = 1
    mode: Literal["worker", "gate"] = "worker"
    task_type = ""

    def __init__(self, session_factory: Callable[[], Session], registry: Any):
        self.session_factory = session_factory
        self.registry = registry

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:  # pragma: no cover
        raise NotImplementedError

    def _qrun(self, ctx: TaskContext, *, retry_if_missing: bool = False) -> QualityRun:
        q = qrun_for_run(ctx.db, ctx.run_id)
        if q is None or q.project_id != ctx.project_id:
            raise TaskFailure("QUALITY_RUN_NOT_FOUND", "The quality run record is missing.", retryable=retry_if_missing)
        return q

    def _view(self, ctx: TaskContext, q: QualityRun) -> source.SourceView:
        try:
            view = source.load(ctx.db, q.verification_workspace_id, q.revision_sha256)
        except source.InputError as exc:
            ctx.db.rollback()
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        ctx.db.rollback()
        return view

    def _checks(self, db: Session, q: QualityRun, family: str | None = None) -> list[QualityCheck]:
        stmt = select(QualityCheck).where(QualityCheck.quality_run_id == q.id)
        if family:
            stmt = stmt.where(QualityCheck.family == family)
        return list(
            db.execute(stmt.order_by(QualityCheck.check_id).execution_options(populate_existing=True)).scalars()
        )

    def _record(
        self,
        ctx: TaskContext,
        q: QualityRun,
        check_id: str,
        result: dict[str, Any],
        *,
        extra_details: dict[str, Any] | None = None,
        evidence: list[dict[str, Any]] | None = None,
        output: Any = None,
    ) -> None:
        """Stores one check's result, its findings and evidence (fenced)."""
        output_bytes = canonical_bytes(output) if output is not None else None

        def write(session: Session) -> None:
            check = session.execute(
                select(QualityCheck).where(QualityCheck.quality_run_id == q.id, QualityCheck.check_id == check_id)
            ).scalar_one()
            if check.status not in ("pending", "running"):
                return  # already recorded (retry after a crash): idempotent
            now = _now()
            evidence_ids = []
            if output_bytes is not None:
                art = artifacts.register(
                    session,
                    organization_id=q.organization_id,
                    project_id=q.project_id,
                    artifact_type="quality_check_output",
                    name=f"quality-{q.id[:8]}-{check_id}.json",
                    data=output_bytes,
                    media_type="application/json",
                    run_id=ctx.run_id,
                    task_id=ctx.task_id,
                    attempt_number=ctx.attempt_number,
                    metadata={
                        "quality_run_id": q.id,
                        "check_id": check_id,
                        "revision_sha256": q.revision_sha256,
                        "guardian_version": GUARDIAN_VERSION,
                    },
                    created_by=q.created_by,
                )
                ev = QualityEvidence(
                    quality_run_id=q.id,
                    project_id=q.project_id,
                    check_id=check_id,
                    kind="analysis_output",
                    artifact_id=art.id,
                    sha256=art.sha256,
                    description=f"{check_id} analysis output",
                    metadata_json={},
                    created_at=now,
                )
                session.add(ev)
                session.flush()
                evidence_ids.append(ev.id)
            for e in evidence or []:
                ev = QualityEvidence(
                    quality_run_id=q.id,
                    project_id=q.project_id,
                    check_id=check_id,
                    kind=e["kind"],
                    artifact_id=e.get("artifact_id"),
                    sha256=e.get("sha256"),
                    description=e["description"][:500],
                    metadata_json=e.get("metadata") or {},
                    created_at=now,
                )
                session.add(ev)
                session.flush()
                evidence_ids.append(ev.id)
            check.status = result["status"]
            check.reason_code = result.get("reason_code")
            check.summary = result.get("summary")
            check.tool = result.get("tool") or {}
            check.metrics = result.get("metrics") or {}
            check.details = {
                **(check.details or {}),
                **(result.get("details") or {}),
                **(extra_details or {}),
                "evidence_ids": evidence_ids,
            }
            check.completed_at = now
            check.started_at = check.started_at or now
            check.duration_ms = int(
                (
                    now - (check.started_at if check.started_at.tzinfo else check.started_at.replace(tzinfo=UTC))
                ).total_seconds()
                * 1000
            )
            limit = get_settings().quality_max_findings
            seen: set[str] = set()
            for f in result.get("findings", [])[:limit]:
                if f["fingerprint"] in seen:
                    continue
                seen.add(f["fingerprint"])
                session.add(
                    QualityFinding(
                        quality_run_id=q.id,
                        project_id=q.project_id,
                        check_id=f["check_id"],
                        fingerprint=f["fingerprint"],
                        rule=f["rule"][:80],
                        rule_version=f["rule_version"],
                        category=f["category"],
                        severity=f["severity"],
                        confidence=f["confidence"],
                        kind=f["kind"],
                        state="new",
                        title=f["title"],
                        description=f["description"],
                        path=(f["path"] or None) and f["path"][:500],
                        line_start=f["line_start"],
                        line_end=f["line_end"],
                        recommendation=f["recommendation"],
                        evidence=f["evidence"],
                        evidence_ids=evidence_ids,
                        revision_sha256=q.revision_sha256,
                        first_seen_at=now,
                        last_seen_at=now,
                        created_at=now,
                    )
                )
            _emit(
                session,
                ctx,
                "QUALITY_CHECK_COMPLETED",
                {
                    "quality_run_id": q.id,
                    "check_id": check_id,
                    "status": check.status,
                    "reason_code": check.reason_code,
                    "findings": len(seen),
                },
            )

        _fenced(ctx, self.session_factory, write)


class InitHandler(_Handler):
    task_type = "quality.init"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx, retry_if_missing=True)
        try:
            view = source.load(ctx.db, q.verification_workspace_id, q.revision_sha256, read_texts=True)
        except source.InputError as exc:
            ctx.db.rollback()
            self._block(ctx, q.id, exc.code, exc.message)
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        ws = ctx.db.get(SandboxWorkspace, q.verification_workspace_id)
        assert ws is not None
        manifest = canonical_bytes(
            {
                "schema": "buildsphere.workspace-manifest/1",
                "revision_sha256": q.revision_sha256,
                "files": [[f.path, f.sha256, f.size_bytes] for f in workspaces.files_of(ctx.db, ws)],
            }
        )
        ctx.db.rollback()

        def write(session: Session) -> None:
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            if row.status == "queued":
                row.status, row.started_at = "running", _now()
            have = session.execute(
                select(QualityEvidence.id).where(
                    QualityEvidence.quality_run_id == q.id, QualityEvidence.kind == "input_manifest"
                )
            ).first()
            if have is None:  # the verified input, so later steps (Recovery Engine) can rebuild it exactly
                art = artifacts.register(
                    session,
                    organization_id=q.organization_id,
                    project_id=q.project_id,
                    artifact_type="quality_input_manifest",
                    name=f"quality-input-{q.id[:8]}.json",
                    data=manifest,
                    media_type="application/json",
                    run_id=ctx.run_id,
                    task_id=ctx.task_id,
                    attempt_number=ctx.attempt_number,
                    metadata={"quality_run_id": q.id, "revision_sha256": q.revision_sha256},
                    created_by=q.created_by,
                )
                session.add(
                    QualityEvidence(
                        quality_run_id=q.id,
                        project_id=q.project_id,
                        check_id=None,
                        kind="input_manifest",
                        artifact_id=art.id,
                        sha256=art.sha256,
                        description="verified input manifest (path, sha256, size)",
                        metadata_json={"revision_sha256": q.revision_sha256},
                        created_at=_now(),
                    )
                )
            row.input_identity = {
                **row.input_identity,
                "verified_files": len(view.files),
                "verified_at": _now().isoformat(),
            }
            _emit(
                session,
                ctx,
                "QUALITY_INPUT_VERIFIED",
                {"quality_run_id": q.id, "files": len(view.files), "revision_sha256": view.revision_sha256},
            )

        _fenced(ctx, self.session_factory, write)
        return TaskOutcome.succeeded(quality_run_id=q.id, files=len(view.files))

    def _block(self, ctx: TaskContext, qrun_id: str, code: str, message: str) -> None:
        def write(session: Session) -> None:
            row = session.get(QualityRun, qrun_id, populate_existing=True)
            assert row is not None
            record_gate(
                session,
                row,
                gates.evaluate(row.resolved_profile, [], [], blocked_reason=code),
                trigger="automatic",
                actor=None,
            )
            row.status, row.failure_code, row.failure_message, row.completed_at = "failed", code, message, _now()

        _fenced(ctx, self.session_factory, write)


class PlanHandler(_Handler):
    task_type = "quality.plan"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        resolved = q.resolved_profile
        wants_migrations = bool({"migrations_static", "migrations_runtime"} & set(profiles.profile_checks(resolved)))
        if q.plan_sha256:  # retry after a crash: the plan exists; finish what may be missing
            pending = [
                c.check_id
                for c in self._checks(ctx.db, q, "migrations")
                if c.status == "pending" and c.check_id == "migrations_static"
            ]
            ctx.db.rollback()
            if pending:
                self._record_migrations_static(ctx, q, migrations.scan(self._view(ctx, q)))
            return TaskOutcome.succeeded(plan_sha256=q.plan_sha256, cached=True)
        view = self._view(ctx, q)
        mig = migrations.scan(view) if wants_migrations else None
        doc = planning.plan(
            view,
            resolved,
            {"id": q.verification_workspace_id, "revision_sha256": q.revision_sha256},
            sandbox_available(),
            mig,
        )
        db = ctx.db
        ws = db.get(SandboxWorkspace, q.verification_workspace_id)
        assert ws is not None
        reasons = sorted(
            {r for e in doc["executions"] for r in sandbox.approval_reasons(db, _request(e["request"]), ws)}
        )
        db.rollback()
        required = set(profiles.required_checks(resolved))

        def write(session: Session) -> None:
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            if row.plan_sha256:
                return
            now = _now()
            for cid, entry in doc["checks"].items():
                planned = entry["status"] == "planned"
                session.add(
                    QualityCheck(
                        quality_run_id=q.id,
                        project_id=q.project_id,
                        check_id=cid,
                        family=entry["family"],
                        required=cid in required,
                        status="pending" if planned else entry["status"],
                        reason_code=entry.get("reason_code"),
                        summary=entry.get("summary"),
                        analyzer_version=GUARDIAN_VERSION,
                        tool={},
                        metrics={},
                        details={"plan": {k: v for k, v in entry.items() if k not in ("check_id", "family")}},
                        completed_at=None if planned else now,
                    )
                )
            row.plan, row.plan_sha256 = doc, doc["plan_sha256"]
            row.requires_approval, row.approval_reasons = bool(reasons), reasons
            delegated = delegation_matches(row, doc) if reasons else None
            if delegated:
                row.approved_plan_sha256, row.approved_at = doc["plan_sha256"], now
                row.approved_by, row.approval_source = delegated.get("approved_by"), delegated["source"]
            elif reasons:
                row.status = "awaiting_approval"
            _emit(
                session,
                ctx,
                "QUALITY_PLAN_CREATED",
                {
                    "quality_run_id": q.id,
                    "plan_sha256": doc["plan_sha256"],
                    "executions": len(doc["executions"]),
                    "checks": {k: v["status"] for k, v in doc["checks"].items()},
                },
            )
            if delegated:
                _emit(
                    session,
                    ctx,
                    "QUALITY_APPROVAL_DELEGATED",
                    {"quality_run_id": q.id, "plan_sha256": doc["plan_sha256"], "source": delegated["source"]},
                )
            elif reasons:
                _emit(
                    session,
                    ctx,
                    "QUALITY_APPROVAL_REQUESTED",
                    {"quality_run_id": q.id, "plan_sha256": doc["plan_sha256"], "reasons": reasons},
                )

        _fenced(ctx, self.session_factory, write)
        if mig is not None and doc["checks"].get("migrations_static", {}).get("status") == "planned":
            self._record_migrations_static(ctx, q, mig)
        return TaskOutcome.succeeded(plan_sha256=doc["plan_sha256"], requires_approval=bool(reasons))

    def _record_migrations_static(self, ctx: TaskContext, q: QualityRun, mig: dict[str, Any]) -> None:
        self._record(
            ctx,
            q,
            "migrations_static",
            {
                "status": mig["status"],
                "reason_code": mig.get("reason_code"),
                "summary": _static_summary("migrations_static", mig),
                "findings": mig["findings"],
                "details": mig["details"],
            },
            output=mig["details"],
        )


def delegation_matches(row: QualityRun, plan_doc: dict[str, Any]) -> dict[str, Any] | None:
    """
    A delegated approval covers this plan only when the run verifies exactly the approved revision with the
    approved profile, and every planned execution uses a curated harness whose hash was approved.
    """
    d = row.approval_delegation
    if not d:
        return None
    harnesses = set(d.get("harness_sha256") or [])
    ok = (
        d.get("revision_sha256") == row.revision_sha256
        and d.get("profile_key") == f"{row.profile_id}@{row.profile_version}"
        and all(e["harness"]["sha256"] in harnesses for e in plan_doc.get("executions", []))
        and bool(d.get("source"))
    )
    return d if ok else None


def _request(r: dict[str, Any]) -> sandbox.ExecutionRequest:
    return sandbox.ExecutionRequest(
        workspace_id=r["workspace_id"],
        workspace_revision=r["workspace_revision"],
        image=r["image"],
        command=tuple(r["command"]),
        purpose=r["purpose"],
        outputs=tuple(r["outputs"]),
        working_dir=r.get("working_dir"),
        environment=tuple(sorted(r["environment"].items())),
        limits=tuple(sorted(r["limits"].items())),
        network=r["network"],
    )


def _static_summary(check_id: str, result: dict[str, Any]) -> str:
    n = len(result.get("findings", []))
    if result["status"] == "not_applicable":
        return "Not applicable to this input."
    if result["status"] in ("not_supported", "error", "incomplete"):
        return str((result.get("details") or {}).get("error") or result.get("summary") or result["status"])
    return f"Analysis completed: {n} finding(s)."


class ApprovalGate(_Handler):
    task_type = "quality.approval"
    mode: Literal["worker", "gate"] = "gate"

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:
        q = qrun_for_run(db, run.id)
        if q is None or not q.plan_sha256:
            return GateDecision("wait", "No plan.")
        if not q.requires_approval:
            return GateDecision("pass", "No project code execution requires approval in this plan.")
        if q.approved_plan_sha256 == q.plan_sha256:
            return GateDecision("pass", "Plan approved.")
        return GateDecision("wait", "Waiting for an owner/admin to approve this exact verification plan.")


class ExecutionFamilyHandler(_Handler):
    """Submits the family's planned sandbox jobs, suspends until they settle, then turns evidence into results."""

    def __init__(self, family: str, session_factory: Callable[[], Session], registry: Any):
        super().__init__(session_factory, registry)
        self.family = family
        self.task_type = f"quality.{family}"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        checks = [
            c for c in self._checks(ctx.db, q, self.family) if (c.details or {}).get("plan", {}).get("execution_key")
        ]
        plan = q.plan
        bound = planning.plan_hash(plan) == q.plan_sha256 and (
            not q.requires_approval or q.approved_plan_sha256 == q.plan_sha256
        )
        executions = {e["key"]: e for e in plan.get("executions", [])}
        pending_submit = [(c.check_id, c.status) for c in checks if c.status == "pending" and not c.sandbox_job_id]
        ctx.db.rollback()
        for check_id, _ in pending_submit:
            ctx.raise_if_cancelled()
            if not bound:
                self._record(
                    ctx,
                    q,
                    check_id,
                    results.check_result(
                        "blocked",
                        summary="The plan no longer matches its approved hash; nothing was executed.",
                        reason_code="PLAN_APPROVAL_MISMATCH",
                    ),
                )
                continue
            self._submit(ctx, q, check_id, executions[check_id])
        db = self.session_factory()
        try:
            rows = self._checks(db, q, self.family)
            waiting = [
                c.sandbox_job_id for c in rows if c.status == "running" and not _job_settled(db, c.sandbox_job_id)
            ]
        finally:
            db.close()
        if waiting:
            job_ids = list(waiting)

            def still_waiting(session: Session) -> bool:
                return any(not _job_settled(session, j) for j in job_ids)

            raise TaskSuspended(f"waiting for {len(job_ids)} sandbox job(s)", still_waiting)
        view: source.SourceView | None = None
        for c in self._checks(ctx.db, q, self.family):
            if c.status != "running" or not c.sandbox_job_id:
                continue
            ctx.db.rollback()
            if view is None:
                view = self._view(ctx, q)
            self._collect(ctx, q, c.check_id, c.sandbox_job_id, (c.details or {}).get("plan", {}), view)
        ctx.db.rollback()
        final = {c.check_id: c.status for c in self._checks(ctx.db, q, self.family)}
        ctx.db.rollback()
        return TaskOutcome.succeeded(checks=final)

    def _submit(self, ctx: TaskContext, q: QualityRun, check_id: str, ex: dict[str, Any]) -> None:
        db = self.session_factory()
        try:
            job, _ = create_execution(
                db,
                self.registry,
                project_id=q.project_id,
                organization_id=q.organization_id,
                req=_request(ex["request"]),
                actor_id=q.created_by,
                idempotency_key=f"quality:{q.id}:{check_id}",
                approval_source=f"{APPROVAL_SOURCE}{q.id}",
            )
            job_id, sandbox_run_id, spec_sha = job.id, job.run_id, job.spec_sha256
        except (sandbox.SandboxError, workspaces.WorkspaceError) as exc:
            db.rollback()
            status = "blocked" if exc.code.startswith(("WORKSPACE", "IMAGE")) else "error"
            self._record(ctx, q, check_id, results.check_result(status, summary=exc.message, reason_code=exc.code))
            return
        finally:
            db.close()

        def write(session: Session) -> None:
            check = session.execute(
                select(QualityCheck).where(QualityCheck.quality_run_id == q.id, QualityCheck.check_id == check_id)
            ).scalar_one()
            if check.status == "pending":
                check.status, check.started_at = "running", _now()
                check.sandbox_job_id, check.sandbox_run_id = job_id, sandbox_run_id
                check.details = {
                    **(check.details or {}),
                    "spec_sha256": spec_sha,
                    "image": ex["request"]["image"],
                    "harness": ex["harness"],
                }
                _emit(
                    session,
                    ctx,
                    "QUALITY_EXECUTION_SUBMITTED",
                    {
                        "quality_run_id": q.id,
                        "check_id": check_id,
                        "sandbox_job_id": job_id,
                        "spec_sha256": spec_sha,
                        "harness": ex["harness"]["label"],
                    },
                )

        _fenced(ctx, self.session_factory, write)

    def _collect(
        self,
        ctx: TaskContext,
        q: QualityRun,
        check_id: str,
        job_id: str,
        plan_entry: dict[str, Any],
        view: source.SourceView,
    ) -> None:
        db = ctx.db
        job = db.get(SandboxJob, job_id, populate_existing=True)
        if job is None or job.project_id != q.project_id:
            self._record(
                ctx,
                q,
                check_id,
                results.check_result("error", summary="The sandbox job is missing.", reason_code="JOB_MISSING"),
            )
            return
        files: dict[str, bytes] = {}
        evidence = []
        for artifact_id in [
            job.stdout_artifact_id,
            job.stderr_artifact_id,
            job.result_artifact_id,
            *job.output_artifact_ids,
        ]:
            if not artifact_id:
                continue
            row = artifacts.get_for_project(db, q.project_id, artifact_id)
            if row is None:
                continue
            evidence.append(
                {
                    "kind": row.artifact_type,
                    "artifact_id": row.id,
                    "sha256": row.sha256,
                    "description": f"{check_id}: {row.name}"[:500],
                    "metadata": {"sandbox_job_id": job.id, "spec_sha256": job.spec_sha256},
                }
            )
            if row.artifact_type == "sandbox_output":
                try:
                    files[str((row.metadata_json or {}).get("path"))] = artifacts.read(db, row).data
                except artifacts.ArtifactIntegrityError:
                    self._record(
                        ctx,
                        q,
                        check_id,
                        results.check_result(
                            "error",
                            summary="An output artifact failed integrity verification.",
                            reason_code="ARTIFACT_INTEGRITY_FAILED",
                        ),
                        evidence=evidence,
                    )
                    db.rollback()
                    return
        jobview = {
            "status": job.status,
            "failure_code": job.failure_code,
            "exit_code": job.exit_code,
            "duration_ms": job.duration_ms,
        }
        sandbox_meta = {
            "sandbox_job_id": job.id,
            "spec_sha256": job.spec_sha256,
            "image": job.image_ref,
            "runtime_profile": job.runtime_profile,
            "backend": job.backend_version,
            "duration_ms": job.duration_ms,
            "exit_code": job.exit_code,
            "limits": (job.spec or {}).get("limits"),
            "oom_killed": (job.resources or {}).get("oom_killed", False),
            "job_status": job.status,
            "job_failure_code": job.failure_code,
        }
        db.rollback()
        third_party = third_party_names(view) if check_id in ("tests", "typecheck") else set()
        if check_id == "build":
            result = results.build(jobview, files, plan_entry)
        elif check_id == "tests":
            result = results.tests(jobview, files, plan_entry, third_party)
        elif check_id == "lint":
            result = results.lint(jobview, files)
        elif check_id == "format":
            result = results.format_check(jobview, files)
        elif check_id == "typecheck":
            result = results.typecheck(jobview, files, third_party)
        elif check_id == "migrations_runtime":
            result = results.migrations_runtime(jobview, files)
        else:  # pragma: no cover - plan only creates executions for the checks above
            result = results.check_result("error", summary="Unknown execution check.", reason_code="UNKNOWN_CHECK")
        self._record(ctx, q, check_id, result, extra_details={"sandbox": sandbox_meta}, evidence=evidence)


class StaticFamilyHandler(_Handler):
    def __init__(self, family: str, session_factory: Callable[[], Session], registry: Any):
        super().__init__(session_factory, registry)
        self.family = family
        self.task_type = f"quality.{family}"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        checks = [c for c in self._checks(ctx.db, q, self.family) if c.status == "pending"]
        baseline = self._baseline(ctx.db, q) if self.family == "api_contract" else None
        stored = latest_policy(ctx.db, q.project_id, "architecture") if self.family == "architecture" else None
        stored_doc = dict(stored.document) if stored else None
        ctx.db.rollback()
        if not checks:
            return TaskOutcome.succeeded(cached=True)
        view = self._view(ctx, q)
        for c in checks:
            ctx.raise_if_cancelled()
            try:
                result, output = self._analyze(c.check_id, view, baseline, stored_doc)
            except (TaskCancelled, TaskFailure, TaskSuspended):
                raise
            except Exception as exc:  # noqa: BLE001 — an analyzer defect is an `error` check, never a pass
                logger.exception("quality check %s failed", c.check_id)
                result, output = (
                    results.check_result(
                        "error", summary=f"Analyzer error ({type(exc).__name__}).", reason_code="ANALYZER_ERROR"
                    ),
                    None,
                )
            self._record(ctx, q, c.check_id, result, output=output)
        return TaskOutcome.succeeded(checks=[c.check_id for c in checks])

    def _baseline(self, db: Session, q: QualityRun) -> dict[str, Any] | None:
        if not q.baseline_run_id:
            return None
        row = db.execute(
            select(QualityCheck).where(
                QualityCheck.quality_run_id == q.baseline_run_id, QualityCheck.check_id == "api_contract"
            )
        ).scalar_one_or_none()
        if row is None or row.project_id != q.project_id or row.status != "completed":
            return None
        return {"run_id": q.baseline_run_id, "routes": (row.details or {}).get("routes", [])}

    def _analyze(
        self,
        check_id: str,
        view: source.SourceView,
        baseline: dict[str, Any] | None,
        stored_policy: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], Any]:
        if check_id == "secrets":
            findings, details = secrets.scan(view)
            return results.check_result(
                "completed",
                summary=f"Scanned {details['files_scanned']} files: "
                f"{len(findings)} potential secret(s) (values redacted).",
                findings=findings,
                metrics={"findings": len(findings)},
                details=details,
            ), details
        if check_id == "sast":
            findings, details = sast.scan(view)
            analyzed = details["python"] + details["javascript"] + details["config"]
            status = "completed" if analyzed else "not_applicable"
            return results.check_result(
                status,
                summary=f"{len(findings)} static indicator(s)/heuristic(s) in {analyzed} files."
                if analyzed
                else "No analyzable source.",
                findings=findings,
                metrics={k: v for k, v in details.items() if isinstance(v, int)},
                details=details,
            ), details
        if check_id == "dependency_vulnerabilities":
            try:
                bundle: vulns.AdvisoryBundle | None = vulns.load_bundle()
                feed_error = None
            except vulns.FeedUnavailable as exc:
                bundle, feed_error = None, str(exc)
            status, reason, findings, details = vulns.scan(view, bundle)
            counts = {
                r: sum(1 for x in details["results"] if x["result"] == r)
                for r in ("vulnerable", "no_known_vulnerabilities", "unknown")
            }
            summary = (
                f"{counts['vulnerable']} vulnerable, {counts['no_known_vulnerabilities']} with no known "
                f"vulnerabilities, {counts['unknown']} unknown."
                if status != "not_applicable"
                else "No dependency manifests or lockfiles."
            )
            if feed_error:
                summary = f"SCAN_INCOMPLETE: {feed_error} " + summary
            return results.check_result(
                status,
                summary=summary,
                reason_code=reason,
                findings=findings,
                metrics=counts,
                details={**details, "feed_error": feed_error},
            ), details
        if check_id == "api_contract":
            res = api_contract.scan(view, static_analysis(view), baseline)
            return results.check_result(
                res["status"], summary=_static_summary(check_id, res), findings=res["findings"], details=res["details"]
            ), res["details"]
        if check_id == "architecture":
            res = architecture_policy.scan(view, static_analysis(view), stored_policy)
            return results.check_result(
                res["status"],
                summary=_static_summary(check_id, res),
                reason_code=res.get("reason_code"),
                findings=res["findings"],
                details=res["details"],
            ), res["details"]
        if check_id == "accessibility":
            res = accessibility.scan(view)
            return results.check_result(
                res["status"], summary=_static_summary(check_id, res), findings=res["findings"], details=res["details"]
            ), res["details"]
        raise ValueError(f"unknown static check {check_id}")  # pragma: no cover


class PerformanceHandler(_Handler):
    task_type = "quality.performance"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        rows = self._checks(ctx.db, q)
        mine = next((c for c in rows if c.check_id == "performance" and c.status == "pending"), None)
        execs = [
            {
                "check_id": c.check_id,
                "status": c.status,
                **{k: (c.details or {}).get("sandbox", {}).get(k) for k in ("duration_ms", "limits", "oom_killed")},
            }
            for c in rows
            if (c.details or {}).get("sandbox")
        ]
        ctx.db.rollback()
        if mine is None:
            return TaskOutcome.succeeded(cached=True)
        view = self._view(ctx, q)
        res = performance.scan(view, execs)
        self._record(
            ctx,
            q,
            "performance",
            results.check_result(
                res["status"],
                summary=_static_summary("performance", res)
                if res["status"] != "completed"
                else f"{len(res['details']['measurements'])} measured execution(s), "
                f"{len(res['details']['large_assets'])} large asset(s); benchmarks not supported.",
                findings=res["findings"],
                details=res["details"],
            ),
            output=res["details"],
        )
        return TaskOutcome.succeeded()


class EvidenceHandler(_Handler):
    """Finding lifecycle states, resource accounting and flaky-test signals."""

    task_type = "quality.evidence"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        ctx.db.rollback()

        def write(session: Session) -> dict[str, Any]:
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            now = _now()
            for c in self._checks(session, row):
                if c.status in ("pending", "running"):  # never left looking like work in progress
                    c.status, c.reason_code = "incomplete", c.reason_code or "NOT_EXECUTED"
                    c.summary = c.summary or "The check did not produce a result."
            findings = list(
                session.execute(select(QualityFinding).where(QualityFinding.quality_run_id == q.id)).scalars()
            )
            states_by_fp = (
                {
                    s.fingerprint: s
                    for s in session.execute(
                        select(QualityFindingState).where(
                            QualityFindingState.project_id == q.project_id,
                            QualityFindingState.fingerprint.in_([f.fingerprint for f in findings]),
                        )
                    ).scalars()
                }
                if findings
                else {}
            )
            counts: dict[str, int] = {}
            for f in findings:
                st = states_by_fp.get(f.fingerprint)
                if st is None:
                    st = QualityFindingState(
                        project_id=q.project_id,
                        fingerprint=f.fingerprint,
                        organization_id=q.organization_id,
                        check_id=f.check_id,
                        rule=f.rule,
                        first_seen_run_id=q.id,
                        first_seen_at=now,
                        last_seen_run_id=q.id,
                        last_seen_at=now,
                        suppression="none",
                    )
                    session.add(st)
                    states_by_fp[f.fingerprint] = st
                f.state = effective_state(st, q.id)
                f.first_seen_at, f.last_seen_at = st.first_seen_at, now
                st.last_seen_run_id, st.last_seen_at = q.id, now
                counts[f.state] = counts.get(f.state, 0) + 1
            jobs = [c for c in self._checks(session, row) if c.sandbox_job_id]
            row.resources = {
                "sandbox_jobs": len(jobs),
                "sandbox_duration_ms": sum(
                    ((c.details or {}).get("sandbox") or {}).get("duration_ms") or 0 for c in jobs
                ),
                "oom_kills": sum(1 for c in jobs if ((c.details or {}).get("sandbox") or {}).get("oom_killed")),
            }
            self._flaky(session, row)
            _emit(
                session,
                ctx,
                "QUALITY_EVIDENCE_AGGREGATED",
                {"quality_run_id": q.id, "findings": len(findings), "states": counts, **row.resources},
            )
            return counts

        return TaskOutcome.succeeded(states=_fenced(ctx, self.session_factory, write))

    def _flaky(self, session: Session, row: QualityRun) -> None:
        mine = session.execute(
            select(QualityCheck).where(QualityCheck.quality_run_id == row.id, QualityCheck.check_id == "tests")
        ).scalar_one_or_none()
        if mine is None or not (mine.details or {}).get("cases"):
            return
        prior = session.execute(
            select(QualityCheck)
            .join(QualityRun, QualityRun.id == QualityCheck.quality_run_id)
            .where(
                QualityRun.project_id == row.project_id,
                QualityRun.revision_sha256 == row.revision_sha256,
                QualityRun.id != row.id,
                QualityCheck.check_id == "tests",
                QualityCheck.status.in_(("passed", "failed")),
            )
            .order_by(QualityCheck.completed_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if prior is None:
            return
        from src.quality.history import _cases, test_changes

        changes = test_changes(
            _cases([{"check_id": "tests", "details": prior.details}]),
            _cases([{"check_id": "tests", "details": mine.details}]),
            True,
        )
        mine.details = {
            **mine.details,
            "flaky_signals": changes["flaky_signals"],
            "flaky_compared_with_run": prior.quality_run_id,
        }


def effective_state(st: QualityFindingState, run_id: str) -> str:
    if st.suppression in ("suppressed", "accepted_risk"):
        expires = st.expires_at.replace(tzinfo=UTC) if st.expires_at and st.expires_at.tzinfo is None else st.expires_at
        if expires is None or expires > _now():
            return st.suppression
    return "new" if st.first_seen_run_id == run_id else "existing"


def run_findings(db: Session, qrun_id: str) -> list[dict[str, Any]]:
    return [
        finding_view(f)
        for f in db.execute(
            select(QualityFinding)
            .where(QualityFinding.quality_run_id == qrun_id)
            .order_by(QualityFinding.check_id, QualityFinding.path, QualityFinding.line_start)
        ).scalars()
    ]


def finding_view(f: QualityFinding) -> dict[str, Any]:
    return {
        "id": f.id,
        "fingerprint": f.fingerprint,
        "check_id": f.check_id,
        "rule": f.rule,
        "rule_version": f.rule_version,
        "category": f.category,
        "severity": f.severity,
        "confidence": f.confidence,
        "kind": f.kind,
        "state": f.state,
        "title": f.title,
        "description": f.description,
        "path": f.path,
        "line_start": f.line_start,
        "line_end": f.line_end,
        "recommendation": f.recommendation,
        "evidence": f.evidence,
        "evidence_ids": f.evidence_ids,
        "revision_sha256": f.revision_sha256,
        "first_seen_at": f.first_seen_at.isoformat(),
        "last_seen_at": f.last_seen_at.isoformat(),
    }


def check_view(c: QualityCheck) -> dict[str, Any]:
    return {
        "id": c.id,
        "check_id": c.check_id,
        "family": c.family,
        "required": c.required,
        "status": c.status,
        "reason_code": c.reason_code,
        "summary": c.summary,
        "analyzer_version": c.analyzer_version,
        "tool": c.tool,
        "metrics": c.metrics,
        "details": c.details,
        "sandbox_job_id": c.sandbox_job_id,
        "sandbox_run_id": c.sandbox_run_id,
        "started_at": c.started_at.isoformat() if c.started_at else None,
        "completed_at": c.completed_at.isoformat() if c.completed_at else None,
        "duration_ms": c.duration_ms,
    }


def record_gate(
    session: Session, row: QualityRun, decision: dict[str, Any], *, trigger: str, actor: str | None
) -> QualityGateDecision:
    gd = QualityGateDecision(
        quality_run_id=row.id,
        project_id=row.project_id,
        outcome=decision["outcome"],
        policy_version=decision["policy_version"],
        trigger=trigger,
        decision=decision,
        decided_by=actor,
        created_at=_now(),
    )
    session.add(gd)
    session.flush()
    row.gate_outcome = decision["outcome"]
    boom.emit(
        session,
        row.run_id,
        "QUALITY_GATE_DECIDED",
        actor=f"user:{actor}" if actor else "quality",
        payload={
            "quality_run_id": row.id,
            "outcome": decision["outcome"],
            "trigger": trigger,
            "decision_id": gd.id,
            "blocking_findings": decision.get("blocking_findings_total", 0),
        },
    )
    return gd


def evaluate_gate(session: Session, row: QualityRun) -> dict[str, Any]:
    checks = [
        check_view(c)
        for c in session.execute(select(QualityCheck).where(QualityCheck.quality_run_id == row.id)).scalars()
    ]
    findings = run_findings(session, row.id)
    # Suppressions decided after the run apply on re-evaluation (current state, not the state at run time).
    states_by_fp = {
        s.fingerprint: s
        for s in session.execute(
            select(QualityFindingState).where(QualityFindingState.project_id == row.project_id)
        ).scalars()
    }
    for f in findings:
        st = states_by_fp.get(f["fingerprint"])
        if st is not None:
            f["state"] = effective_state(st, row.id)
    return gates.evaluate(row.resolved_profile, checks, findings)


class GateHandler(_Handler):
    task_type = "quality.gate"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        ctx.db.rollback()

        def write(session: Session) -> str:
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            existing = session.execute(
                select(QualityGateDecision).where(
                    QualityGateDecision.quality_run_id == q.id, QualityGateDecision.trigger == "automatic"
                )
            ).first()
            if existing is not None:
                return row.gate_outcome or ""
            decision = evaluate_gate(session, row)
            record_gate(session, row, decision, trigger="automatic", actor=None)
            return decision["outcome"]

        return TaskOutcome.succeeded(outcome=_fenced(ctx, self.session_factory, write))


class ReportHandler(_Handler):
    task_type = "quality.report"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        ctx.db.rollback()

        def write(session: Session) -> dict[str, Any]:
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            have = session.execute(select(QualityReport).where(QualityReport.quality_run_id == q.id)).first()
            if have is not None:
                return {"cached": True}
            gd = latest_gate(session, q.id)
            doc = build_report(session, row, gd)
            ids = store_report(session, ctx, row, doc, gd)
            row.status, row.completed_at = "completed", _now()
            _emit(session, ctx, "QUALITY_REPORT_GENERATED", {"quality_run_id": q.id, **ids})
            return ids

        return TaskOutcome.succeeded(**_fenced(ctx, self.session_factory, write))


def latest_gate(session: Session, qrun_id: str) -> QualityGateDecision | None:
    return session.execute(
        select(QualityGateDecision)
        .where(QualityGateDecision.quality_run_id == qrun_id)
        .order_by(QualityGateDecision.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def build_report(session: Session, row: QualityRun, gd: QualityGateDecision | None) -> dict[str, Any]:
    checks = [
        check_view(c)
        for c in session.execute(
            select(QualityCheck).where(QualityCheck.quality_run_id == row.id).order_by(QualityCheck.check_id)
        ).scalars()
    ]
    evidence = [
        {
            "id": e.id,
            "check_id": e.check_id,
            "kind": e.kind,
            "artifact_id": e.artifact_id,
            "sha256": e.sha256,
            "description": e.description,
        }
        for e in session.execute(select(QualityEvidence).where(QualityEvidence.quality_run_id == row.id)).scalars()
    ]
    run_doc = {
        "id": row.id,
        "project_id": row.project_id,
        "organization_id": row.organization_id,
        "status": row.status,
        "profile_key": f"{row.profile_id}@{row.profile_version}",
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat(),
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "run_id": row.run_id,
        "input_identity": row.input_identity,
        "resolved_profile": row.resolved_profile,
        "plan_sha256": row.plan_sha256,
    }
    return reports.build(
        run_doc,
        checks,
        run_findings(session, row.id),
        gd.decision if gd else None,
        evidence,
        {**row.environment, "resources": row.resources},
    )


def store_report(
    session: Session, ctx: TaskContext | None, row: QualityRun, doc: dict[str, Any], gd: QualityGateDecision | None
) -> dict[str, Any]:
    out = {}
    for fmt, data, media in (
        ("json", canonical_bytes(doc), "application/json"),
        ("markdown", reports.markdown(doc).encode("utf-8"), "text/markdown"),
    ):
        art = artifacts.register(
            session,
            organization_id=row.organization_id,
            project_id=row.project_id,
            artifact_type="quality_report",
            name=f"quality-report-{row.id[:8]}-{(gd.id[:8] if gd else 'none')}.{'json' if fmt == 'json' else 'md'}",
            data=data,
            media_type=media,
            run_id=row.run_id,
            task_id=ctx.task_id if ctx else None,
            attempt_number=ctx.attempt_number if ctx else None,
            metadata={
                "quality_run_id": row.id,
                "format": fmt,
                "gate_decision_id": gd.id if gd else None,
                "gate_outcome": gd.outcome if gd else None,
                "revision_sha256": row.revision_sha256,
            },
            created_by=row.created_by,
        )
        rep = QualityReport(
            quality_run_id=row.id,
            project_id=row.project_id,
            format=fmt,
            artifact_id=art.id,
            sha256=art.sha256,
            gate_decision_id=gd.id if gd else None,
            created_at=_now(),
        )
        session.add(rep)
        session.add(
            QualityEvidence(
                quality_run_id=row.id,
                project_id=row.project_id,
                check_id=None,
                kind="report",
                artifact_id=art.id,
                sha256=art.sha256,
                description=f"quality report ({fmt})",
                metadata_json={"gate_decision_id": gd.id if gd else None},
                created_at=_now(),
            )
        )
        session.flush()
        out[f"{fmt}_artifact_id"] = art.id
    return out


class CleanupHandler(_Handler):
    """Verifies every sandbox job of the run is finished and cleaned, then retires the verification workspace."""

    task_type = "quality.cleanup"

    def run(self, ctx: TaskContext) -> TaskOutcome:
        q = self._qrun(ctx)
        jobs = [c.sandbox_job_id for c in self._checks(ctx.db, q) if c.sandbox_job_id]
        ctx.db.rollback()
        db = self.session_factory()
        try:
            unsettled = [j for j in jobs if not _job_settled(db, j)]
            for j in unsettled:
                cancel_job(db, self.registry, j, actor="system:quality-cleanup")
            db.expire_all()
            rows = [db.get(SandboxJob, j) for j in jobs]
            cleanup_failed = [r.id for r in rows if r is not None and r.cleanup_status == "failed"]
            still = [j for j in jobs if not _job_settled(db, j)]
        finally:
            db.close()
        if still:
            raise TaskFailure("SANDBOX_JOBS_RUNNING", "Sandbox jobs are still finishing; retrying.", retryable=True)

        def write(session: Session) -> None:
            ws = session.get(SandboxWorkspace, q.verification_workspace_id)
            if ws is not None and ws.status != "cleaned":
                session.execute(delete(SandboxWorkspaceFile).where(SandboxWorkspaceFile.workspace_id == ws.id))
                ws.status, ws.cleaned_at, ws.file_count, ws.total_bytes = "cleaned", _now(), 0, 0
            row = session.get(QualityRun, q.id, populate_existing=True)
            assert row is not None
            row.resources = {
                **(row.resources or {}),
                "cleanup": "done" if not cleanup_failed else "partial",
                "sandbox_cleanup_failed": cleanup_failed,
            }
            _emit(
                session,
                ctx,
                "QUALITY_CLEANED",
                {"quality_run_id": q.id, "sandbox_jobs": len(jobs), "cleanup_failed": cleanup_failed},
            )

        _fenced(ctx, self.session_factory, write)
        return TaskOutcome.succeeded(sandbox_jobs=len(jobs), cleanup_failed=cleanup_failed)


# ── waking suspended families; run-level synchronization ─────────────────────


def wake(session_factory: Callable[[], Session], registry: Any, sandbox_run_id: str) -> bool:
    """After a sandbox run finished: resume the quality family task waiting for it (if all its jobs settled)."""
    db = session_factory()
    try:
        check = db.execute(
            select(QualityCheck).where(QualityCheck.sandbox_run_id == sandbox_run_id)
        ).scalar_one_or_none()
        if check is None:
            return False
        q = db.get(QualityRun, check.quality_run_id)
        if q is None:
            return False
        return _release_if_ready(db, registry, q, check.family)
    finally:
        db.close()


def _release_if_ready(db: Session, registry: Any, q: QualityRun, family: str) -> bool:
    task = db.execute(select(Task).where(Task.run_id == q.run_id, Task.key == family)).scalar_one_or_none()
    if task is None or task.status != states.WAITING_APPROVAL:
        return False
    jobs = [
        c.sandbox_job_id
        for c in db.execute(
            select(QualityCheck).where(QualityCheck.quality_run_id == q.id, QualityCheck.family == family)
        ).scalars()
        if c.sandbox_job_id
    ]
    if any(not _job_settled(db, j) for j in jobs):
        return False
    try:
        boom.release_suspended(db, registry, q.run_id, task.id, actor="system:quality")
        return True
    except boom.InvalidRunState:
        db.rollback()
        return False


def sync_finished_run(session_factory: Callable[[], Session], registry: Any, run_id: str) -> None:
    """A quality Boom run ended: record cancellation/failure and stop its sandbox jobs."""
    db = session_factory()
    try:
        q = qrun_for_run(db, run_id)
        run = db.get(WorkflowRun, run_id)
        if q is None or run is None:
            return
        if q.status not in TERMINAL_RUN_STATES:
            q.status = (
                "cancelled"
                if run.status == states.RUN_CANCELLED
                else ("failed" if run.status == states.RUN_FAILED else q.status)
            )
            if q.status in ("cancelled", "failed"):
                q.failure_code = (
                    q.failure_code or run.error_code or ("CANCELLED" if q.status == "cancelled" else "RUN_FAILED")
                )
                q.completed_at = q.completed_at or _now()
            db.commit()
        if run.status != states.RUN_COMPLETED:
            for c in db.execute(select(QualityCheck).where(QualityCheck.quality_run_id == q.id)).scalars().all():
                if c.sandbox_job_id and not _job_settled(db, c.sandbox_job_id):
                    cancel_job(db, registry, c.sandbox_job_id, actor="system:quality")
    finally:
        db.close()


def reconcile(session_factory: Callable[[], Session], registry: Any, project_id: str | None = None) -> dict[str, Any]:
    """Recovery after crashes: wakes suspended families whose sandbox jobs settled; syncs finished runs."""
    db = session_factory()
    woken, synced = [], []
    try:
        stmt = select(QualityRun).where(QualityRun.status.not_in(tuple(TERMINAL_RUN_STATES)))
        if project_id:
            stmt = stmt.where(QualityRun.project_id == project_id)
        runs = list(db.execute(stmt).scalars())
        for q in runs:
            run = db.get(WorkflowRun, q.run_id)
            if run is not None and run.status in states.RUN_TERMINAL:
                synced.append(q.id)
                continue
            for family in EXECUTION_FAMILIES:
                if _release_if_ready(db, registry, q, family):
                    woken.append(f"{q.id}:{family}")
    finally:
        db.close()
    for qid in synced:
        db2 = session_factory()
        try:
            row = db2.get(QualityRun, qid)
            run_id = row.run_id if row else None
        finally:
            db2.close()
        if run_id:
            sync_finished_run(session_factory, registry, run_id)
    return {"woken": woken, "synced": synced}


def _hook(session_factory: Callable[[], Session], registry: Any) -> Callable[[Session, Any], None]:
    def on_run_finished(db: Session, run: Any) -> None:
        workflow, run_id = run.workflow_type, run.id
        if workflow not in (SANDBOX_WORKFLOW, WORKFLOW):
            return

        def after_commit(_session: Session) -> None:
            try:
                if workflow == SANDBOX_WORKFLOW:
                    wake(session_factory, registry, run_id)
                else:
                    sync_finished_run(session_factory, registry, run_id)
            except Exception:  # noqa: BLE001 — recovery: quality reconcile wakes anything missed
                logger.exception("quality post-commit hook failed for run %s", run_id)

        event.listen(db, "after_commit", after_commit, once=True)

    return on_run_finished


def register(registry: Any, session_factory: Callable[[], Session]) -> None:
    handlers: list[_Handler] = [
        InitHandler(session_factory, registry),
        PlanHandler(session_factory, registry),
        ApprovalGate(session_factory, registry),
        PerformanceHandler(session_factory, registry),
        EvidenceHandler(session_factory, registry),
        GateHandler(session_factory, registry),
        ReportHandler(session_factory, registry),
        CleanupHandler(session_factory, registry),
        *[ExecutionFamilyHandler(f, session_factory, registry) for f in EXECUTION_FAMILIES],
        *[StaticFamilyHandler(f, session_factory, registry) for f in STATIC_FAMILIES],
    ]
    for h in handlers:
        registry.register_handler(h)
    registry.register_workflow(quality_workflow())
    registry.set_workflow_owner(WORKFLOW, "quality")
    registry.add_run_finished_hook(_hook(session_factory, registry))


def plan_view(q: QualityRun) -> dict[str, Any]:
    """What an approver sees: every sandbox request plus the readable source of each harness."""
    from src.quality.harness import HARNESSES

    by_label = {h.label: h for h in HARNESSES.values()}
    return {
        "plan_sha256": q.plan_sha256,
        "requires_approval": q.requires_approval,
        "approval_reasons": q.approval_reasons,
        "approved": q.approved_plan_sha256 == q.plan_sha256 if q.requires_approval else None,
        "detected": (q.plan or {}).get("detected"),
        "checks": (q.plan or {}).get("checks"),
        "executions": [
            {
                "check_id": e["check_id"],
                "image": e["request"]["image"],
                "purpose": e["request"]["purpose"],
                "limits": e["request"]["limits"],
                "network": e["request"]["network"],
                "command_sha256": sha256_hex(e["request"]["command"]),
                "harness": {
                    **e["harness"],
                    "source": by_label[e["harness"]["label"]].program if e["harness"]["label"] in by_label else None,
                },
            }
            for e in (q.plan or {}).get("executions", [])
        ],
    }


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)
