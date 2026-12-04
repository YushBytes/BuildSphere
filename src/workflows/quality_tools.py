"""
Quality Guardian agent tools (Phase 7): READ-ONLY views of a deterministic
quality run for the Quality Analyst agent. There is deliberately no tool that
suppresses findings, changes a gate, edits code or starts executions: the
deterministic Quality Guardian is the source of truth and an agent
explanation cannot override it. The run is the one named in the agent's
validated input, scoped to the execution's project and organization.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.agents.contracts import Permission, ToolDefinition, ToolError
from src.agents.engine import ToolContext


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _qrun(db: Session, ctx: ToolContext) -> Any:
    from src.quality.models import QualityRun

    run_id = str(ctx.agent.input.get("quality_run_id", ""))
    q = db.get(QualityRun, run_id)
    if q is None or q.project_id != ctx.agent.project_id or q.organization_id != ctx.agent.organization_id:
        raise ToolError("QUALITY_RUN_NOT_FOUND", "The quality run is not available to this execution.")
    if q.status != "completed":
        raise ToolError("QUALITY_RUN_NOT_COMPLETED", "The quality run has not completed.")
    return q


class NoInput(_Strict):
    pass


class SummaryOutput(_Strict):
    quality_run_id: str
    gate_outcome: str | None
    gate_reasons: list[dict[str, Any]]
    profile: str
    revision_sha256: str
    checks: list[dict[str, Any]]
    finding_counts: dict[str, int]


def quality_summary(ctx: ToolContext, value: BaseModel) -> SummaryOutput:
    from src.quality.models import QualityCheck, QualityFinding, QualityGateDecision

    db = ctx.session_factory()
    try:
        q = _qrun(db, ctx)
        gd = db.execute(
            select(QualityGateDecision)
            .where(QualityGateDecision.quality_run_id == q.id)
            .order_by(QualityGateDecision.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        checks = [
            {
                "check_id": c.check_id,
                "status": c.status,
                "required": c.required,
                "reason_code": c.reason_code,
                "summary": (c.summary or "")[:300],
            }
            for c in db.execute(
                select(QualityCheck).where(QualityCheck.quality_run_id == q.id).order_by(QualityCheck.check_id)
            ).scalars()
        ]
        counts: dict[str, int] = {}
        for (sev,) in db.execute(select(QualityFinding.severity).where(QualityFinding.quality_run_id == q.id)).all():
            counts[sev] = counts.get(sev, 0) + 1
        return SummaryOutput(
            quality_run_id=q.id,
            gate_outcome=gd.outcome if gd else None,
            gate_reasons=(gd.decision.get("reasons", []) if gd else [])[:30],
            profile=f"{q.profile_id}@{q.profile_version}",
            revision_sha256=q.revision_sha256,
            checks=checks,
            finding_counts=counts,
        )
    finally:
        db.close()


class FindingsInput(_Strict):
    check_id: Annotated[str, StringConstraints(max_length=40)] | None = None
    min_severity: Literal["critical", "high", "medium", "low", "info"] = "low"
    limit: int = Field(default=30, ge=1, le=100)


class FindingsOutput(_Strict):
    findings: list[dict[str, Any]]
    total: int


def quality_findings(ctx: ToolContext, value: BaseModel) -> FindingsOutput:
    from src.quality.contracts import SEVERITY_RANK
    from src.quality.models import QualityFinding

    assert isinstance(value, FindingsInput)
    db = ctx.session_factory()
    try:
        q = _qrun(db, ctx)
        stmt = select(QualityFinding).where(QualityFinding.quality_run_id == q.id)
        if value.check_id:
            stmt = stmt.where(QualityFinding.check_id == value.check_id)
        rows = [f for f in db.execute(stmt).scalars() if SEVERITY_RANK[f.severity] >= SEVERITY_RANK[value.min_severity]]
        rows.sort(key=lambda f: (-SEVERITY_RANK[f.severity], f.check_id, f.path or ""))
        return FindingsOutput(
            total=len(rows),
            findings=[
                {
                    "id": f.id,
                    "check_id": f.check_id,
                    "rule": f.rule,
                    "severity": f.severity,
                    "confidence": f.confidence,
                    "kind": f.kind,
                    "state": f.state,
                    "title": f.title,
                    "path": f.path,
                    "line": f.line_start,
                    "evidence_ids": f.evidence_ids,
                }
                for f in rows[: value.limit]
            ],
        )
    finally:
        db.close()


QUALITY_TOOLS = (
    ToolDefinition(
        "quality.get_summary",
        1,
        "Gate outcome and reasons, check statuses (with reason codes) and finding counts of the quality run "
        "named in the input. Read-only.",
        NoInput,
        SummaryOutput,
        frozenset({Permission.QUALITY_READ}),
        quality_summary,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "quality.list_findings",
        1,
        "Findings of the quality run (most severe first) with their kind (tool_result, scanner_result, "
        "static_indicator, heuristic, policy_violation, recommendation) and evidence ids. Read-only.",
        FindingsInput,
        FindingsOutput,
        frozenset({Permission.QUALITY_READ}),
        quality_findings,
        timeout_seconds=10,
    ),
)
