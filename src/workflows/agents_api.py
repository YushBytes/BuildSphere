"""
Agent Runtime API (Phase 4). Every route needs the service API key and a
resolved platform user (ADR-012: `dev_header` is an unverified development
stub, not production authentication).

- GET  /v1/agents, /v1/agents/{agent_id}?version=      registered definitions
- POST /v1/projects/{id}/agent-executions              202: run through Boom (Idempotency-Key)
- GET  /v1/projects/{id}/agent-executions[/{exec_id}]  status and structured result
- GET  /v1/projects/{id}/agent-executions/{exec_id}/actions | /approvals
- POST /v1/projects/{id}/agent-approvals/{approval_id}/decision   owner/admin; echo operation_sha256
"""

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.agents.contracts import AgentDefinition, AgentResult, UsageSummary
from src.agents.models import AgentAction, AgentApproval, AgentExecution
from src.agents.registry import AgentRegistry, UnknownAgent
from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine import states as S
from src.boom.engine.api import get_registry
from src.boom.engine.models import Task
from src.boom.specification_intake import SpecificationRejected, accept_snapshot
from src.intelligence.service import IntelligenceService
from src.platform.api.deps import get_admin_project, get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.models import Project, User
from src.platform.services import audit
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError
from src.platform.usage.service import task_usage

from .agents import AGENT_WORKFLOW, build_agent_registry, ensure_execution, execution_input

router = APIRouter(dependencies=[Depends(require_api_key)], tags=["agents"])


def get_agent_registry(request: Request) -> AgentRegistry:
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None:
        registry = request.app.state.agent_registry = build_agent_registry()
    return registry


def _error(status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "detail": detail, **extra})


# ── Definitions ─────────────────────────────────────────────────────────────


def _definition_view(agents: AgentRegistry, d: AgentDefinition, *, full: bool) -> dict[str, Any]:
    view: dict[str, Any] = {
        "agent_id": d.agent_id,
        "version": d.version,
        "description": d.description,
        "capabilities": list(d.capabilities),
        "permissions": sorted(p.value for p in d.permissions),
        "tools": list(d.tools),
        "snapshot": d.snapshot,
        "max_steps": d.max_steps,
        "max_total_tokens": d.max_total_tokens,
        "timeout_seconds": d.timeout_seconds,
    }
    if full:
        view["input_schema"] = d.input_model.model_json_schema()
        view["output_schema"] = d.output_model.model_json_schema()
        view["tool_details"] = [
            {
                "tool": t.ref,
                "description": t.description,
                "permissions": sorted(p.value for p in t.permissions),
                "requires_approval": t.requires_approval,
                "mutating": t.mutating,
                "external_side_effects": t.external_side_effects,
                "timeout_seconds": t.timeout_seconds,
                "input_schema": t.input_model.model_json_schema(),
            }
            for t in (agents.tools.get(ref) for ref in d.tools)
        ]
    return view


@router.get("/v1/agents")
def list_agents(_: User = Depends(get_current_user), agents: AgentRegistry = Depends(get_agent_registry)):
    return {"items": [_definition_view(agents, d, full=False) for d in agents.list()]}


@router.get("/v1/agents/{agent_id}")
def get_agent(
    agent_id: str,
    version: int | None = Query(None, ge=1),
    _: User = Depends(get_current_user),
    agents: AgentRegistry = Depends(get_agent_registry),
):
    try:
        return _definition_view(agents, agents.get(agent_id, version), full=True)
    except UnknownAgent:
        return _error(404, "unknown_agent", "No such agent or version.")


# ── Executions ──────────────────────────────────────────────────────────────


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=64)
    version: int | None = Field(default=None, ge=1)
    input: dict[str, Any] = Field(default_factory=dict)
    snapshot_version: int | None = Field(default=None, ge=1)
    artifact_ids: list[str] = Field(default_factory=list, max_length=20)


def _task(db: Session, run_id: str) -> Task | None:
    return db.execute(select(Task).where(Task.run_id == run_id, Task.key == "agent")).scalar_one_or_none()


def _status(execution: AgentExecution, task: Task | None) -> str:
    if execution.status in ("succeeded", "failed"):
        return execution.status
    if task is None:
        return "queued"
    return {
        S.WAITING_APPROVAL: "awaiting_approval",
        S.FAILED: "failed",
        S.CANCELLED: "cancelled",
        S.CANCEL_REQUESTED: "running",
        S.CLAIMED: "running",
        S.RUNNING: "running",
        S.RETRY_WAIT: "running",
        S.SUCCEEDED: "succeeded",
        S.SKIPPED: "cancelled",
    }.get(task.status, "queued")


def _result(db: Session, execution: AgentExecution) -> dict[str, Any]:
    task = _task(db, execution.run_id)
    actions = list(
        db.execute(
            select(AgentAction).where(AgentAction.execution_id == execution.id).order_by(AgentAction.seq)
        ).scalars()
    )
    status = _status(execution, task)
    error_code, error_message = execution.error_code, execution.error_message
    if status in ("failed", "cancelled") and not error_code and task is not None:
        error_code, error_message = task.error_code, task.error_message
    artifact_ids = [execution.result_artifact_id] if execution.result_artifact_id else []
    artifact_ids += [
        a.observation["artifact_id"]
        for a in actions
        if a.status == "executed"
        and isinstance(a.observation, dict)
        and "artifact_id" in a.observation
        and a.tool_ref
        and a.tool_ref.startswith("plan.propose_changes")
    ]
    result = AgentResult(
        execution_id=execution.id,
        agent_id=execution.agent_id,
        agent_version=execution.agent_version,
        status=status,
        output=execution.output,
        completion_reason=execution.completion_reason,
        error_code=error_code,
        error_message=error_message,
        steps_used=execution.steps_used,
        actions=[
            {
                "seq": a.seq,
                "step": a.step,
                "kind": a.kind,
                "tool": a.tool_ref,
                "status": a.status,
                "input_sha256": a.input_sha256,
                "error_code": a.error_code,
                "duration_ms": a.duration_ms,
            }
            for a in actions
        ],
        artifact_ids=artifact_ids,
        usage=UsageSummary(**task_usage(db, task.id)) if task is not None else UsageSummary(),
        started_at=execution.started_at,
        completed_at=execution.completed_at,
    )
    return {
        **result.model_dump(mode="json"),
        "run_id": execution.run_id,
        "snapshot_version": execution.snapshot_version,
        "created_at": execution.created_at.isoformat(),
    }


def _execution(db: Session, project: Project, execution_id: str) -> AgentExecution:
    row = db.get(AgentExecution, execution_id)
    if row is None or row.project_id != project.id:
        raise NotFoundError(f"Agent execution {execution_id} not found.")
    return row


@router.post("/v1/projects/{project_id}/agent-executions", status_code=202)
def submit_execution(
    payload: ExecutionRequest,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    agents: AgentRegistry = Depends(get_agent_registry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=255),
):
    try:
        definition = agents.get(payload.agent_id, payload.version)
    except UnknownAgent:
        return _error(404, "unknown_agent", "No such agent or version.")
    try:
        parsed = definition.input_model.model_validate(payload.input)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "input" for e in exc.errors()})
        return _error(
            422, "invalid_agent_input", "The input does not match the agent's input schema.", fields=fields[:20]
        )
    if definition.snapshot == "required" and payload.snapshot_version is None:
        return _error(422, "snapshot_required", f"{definition.ref} needs an approved snapshot_version.")
    if definition.snapshot == "none" and payload.snapshot_version is not None:
        return _error(422, "snapshot_not_accepted", f"{definition.ref} does not take a snapshot.")
    problems = definition.check_input(parsed, payload.snapshot_version is not None) if definition.check_input else []
    if problems:
        return _error(422, "invalid_agent_input", "; ".join(problems))
    for artifact_id in payload.artifact_ids:
        if artifacts.get_for_project(db, project.id, artifact_id) is None:
            return _error(404, "artifact_not_found", f"Artifact {artifact_id} not found in this project.")
    snapshot = None
    if payload.snapshot_version is not None:
        try:
            accepted = accept_snapshot(
                IntelligenceService(db).snapshot_source(project),
                project_id=project.id,
                organization_id=project.organization_id,
                version=payload.snapshot_version,
            )
        except SpecificationRejected as exc:
            return _error(409, exc.code.lower(), str(exc))
        snapshot = (accepted.snapshot.snapshot_id, accepted.snapshot.version, accepted.snapshot.content_sha256)
    validated = parsed.model_dump(mode="json")
    try:
        run, created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=AGENT_WORKFLOW,
            run_input=execution_input(
                definition.agent_id, definition.version, validated, payload.artifact_ids, payload.snapshot_version
            ),
            actor_id=user.id,
            idempotency_key=idempotency_key,
            snapshot=snapshot,
        )
    except engine.RunConflict as exc:
        return _error(409, "idempotency_conflict", str(exc))
    execution = ensure_execution(db, run)
    response.status_code = 202 if created else 200
    return _result(db, execution)


@router.get("/v1/projects/{project_id}/agent-executions")
def list_executions(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(AgentExecution).where(AgentExecution.project_id == project.id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(AgentExecution.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_result(db, r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/v1/projects/{project_id}/agent-executions/{execution_id}")
def get_execution(execution_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _result(db, _execution(db, project, execution_id))


@router.get("/v1/projects/{project_id}/agent-executions/{execution_id}/actions")
def get_actions(execution_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    execution = _execution(db, project, execution_id)
    rows = db.execute(
        select(AgentAction).where(AgentAction.execution_id == execution.id).order_by(AgentAction.seq)
    ).scalars()
    return {
        "items": [
            {
                "seq": a.seq,
                "step": a.step,
                "kind": a.kind,
                "tool": a.tool_ref,
                "status": a.status,
                "input": a.input,
                "input_sha256": a.input_sha256,
                "result": a.observation,
                "error_code": a.error_code,
                "attempt": a.attempt_number,
                "duration_ms": a.duration_ms,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


def _approval_view(a: AgentApproval) -> dict[str, Any]:
    return {
        "id": a.id,
        "execution_id": a.execution_id,
        "tool": a.tool_ref,
        "operation_sha256": a.operation_sha256,
        "status": a.status,
        "requested_at": a.requested_at.isoformat(),
        "expires_at": a.expires_at.isoformat(),
        "decided_by": a.decided_by,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "note": a.note,
    }


@router.get("/v1/projects/{project_id}/agent-approvals")
def list_project_approvals(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    status: Literal["pending", "approved", "rejected", "expired"] | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """
    Agent tool approvals of this project (Phase 11: the Approval Center). Read-only: decisions still go through
    POST /agent-approvals/{id}/decision, which applies the same authorization and exact operation-hash binding.
    """
    stmt = select(AgentApproval).where(
        AgentApproval.project_id == project.id, AgentApproval.organization_id == project.organization_id
    )
    if status:
        stmt = stmt.where(AgentApproval.status == status)
    rows = db.execute(stmt.order_by(AgentApproval.requested_at.desc()).limit(limit)).scalars()
    items = []
    for a in rows:
        view = _approval_view(a)
        execution = db.get(AgentExecution, a.execution_id)
        view["agent_id"] = execution.agent_id if execution else None
        items.append(view)
    return {"items": items}


@router.get("/v1/projects/{project_id}/agent-executions/{execution_id}/approvals")
def get_approvals(execution_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    execution = _execution(db, project, execution_id)
    rows = db.execute(
        select(AgentApproval).where(AgentApproval.execution_id == execution.id).order_by(AgentApproval.requested_at)
    ).scalars()
    items = []
    for a in rows:
        view = _approval_view(a)
        action = db.get(AgentAction, a.action_id)
        view["input"] = action.input if action else None  # what the approver is asked to authorize
        items.append(view)
    return {"items": items}


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    operation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(default=None, max_length=2000)


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


@router.post("/v1/projects/{project_id}/agent-approvals/{approval_id}/decision")
def decide_approval(
    approval_id: str,
    payload: DecisionRequest,
    project: Project = Depends(get_admin_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    approval = db.get(AgentApproval, approval_id)
    if approval is None or approval.project_id != project.id:
        raise NotFoundError(f"Approval {approval_id} not found.")
    if approval.status != "pending":
        return _error(409, "approval_not_pending", f"This approval is already {approval.status}.")
    task = db.get(Task, approval.task_id)
    if task is None or task.status not in (S.WAITING_APPROVAL, *S.IN_FLIGHT):
        # Cancelled or finished executions cannot be authorized after the fact.
        return _error(409, "execution_not_waiting", "The execution is no longer waiting for this approval.")
    if payload.operation_sha256 != approval.operation_sha256:
        return _error(409, "operation_mismatch", "The hash does not match the operation awaiting approval.")
    now = datetime.now(UTC)
    expired = now >= _aware(approval.expires_at)
    new_status = "expired" if expired else payload.decision
    result = db.execute(
        update(AgentApproval)
        .where(AgentApproval.id == approval.id, AgentApproval.status == "pending")
        .values(
            status=new_status,
            decided_by=None if expired else user.id,
            decided_at=now,
            note=None if expired else payload.note,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        return _error(409, "approval_not_pending", "This approval was decided concurrently.")
    try:
        engine.lock_run(db, approval.run_id, now)
        engine.emit(
            db,
            approval.run_id,
            "AGENT_APPROVAL_DECIDED",
            actor=f"user:{user.id}",
            task_id=approval.task_id,
            payload={"approval_id": approval.id, "tool": approval.tool_ref, "decision": new_status},
        )
        audit.record(
            db,
            action=f"agent.approval.{new_status}",
            resource_type="agent_approval",
            resource_id=approval.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=user.id,
            metadata={"tool": approval.tool_ref, "operation_sha256": approval.operation_sha256},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    try:  # if the task has not finished suspending yet, its under-lock recheck sees this decision
        engine.release_suspended(db, registry, approval.run_id, approval.task_id, actor=f"user:{user.id}")
    except engine.InvalidRunState:
        db.rollback()
    db.expire_all()
    if expired:
        return _error(409, "approval_expired", "The approval request expired; the operation will not run.")
    refreshed = db.get(AgentApproval, approval.id)
    assert refreshed is not None
    return _approval_view(refreshed)
