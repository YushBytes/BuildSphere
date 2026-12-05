"""
Delivery Platform agent tools (Phase 9): READ-ONLY views of one delivery case
for the Release Analyst. There is no tool that approves, commits, pushes,
builds, deploys, rolls back or waives anything, and no tool can see a secret
value or credential reference: agents summarize and flag risks; deterministic
rules decide eligibility; people approve.
"""

import json
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints

from src.agents.contracts import Permission, ToolDefinition, ToolError
from src.agents.engine import ToolContext

MAX_DIFF = 24 * 1024


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _case(db: Any, ctx: ToolContext) -> Any:
    from src.delivery.models import DeliveryCase

    case = db.get(DeliveryCase, str(ctx.agent.input.get("case_id", "")))
    if case is None or case.project_id != ctx.agent.project_id or case.organization_id != ctx.agent.organization_id:
        raise ToolError("CASE_NOT_FOUND", "The delivery case is not available to this execution.")
    return case


class NoInput(_Strict):
    pass


class CaseOutput(_Strict):
    case_id: str
    state: str
    stage: str
    quality: dict[str, Any] | None
    recovery: dict[str, Any] | None
    eligibility_checks: list[dict[str, Any]]
    waiver: dict[str, Any] | None
    repository: dict[str, Any]
    files: list[dict[str, Any]]
    releases: list[dict[str, Any]]
    deployments: list[dict[str, Any]]
    limitations: list[str]


def delivery_case(ctx: ToolContext, value: BaseModel) -> CaseOutput:
    from src.workflows import delivery as dw

    db = ctx.session_factory()
    try:
        case = _case(db, ctx)
        doc = dw.report_document(db, case.id)
        ch = doc["chain"]
        repo = {k: v for k, v in ch["repository"].items() if k not in ("files",)}
        return CaseOutput(
            case_id=case.id,
            state=case.state,
            stage=case.stage,
            quality=ch["quality"],
            recovery=ch["recovery"],
            eligibility_checks=(case.eligibility or {}).get("checks", [])[:20],
            waiver={k: v for k, v in (case.waiver or {}).items() if k != "requested_by"} or None,
            repository=repo,
            files=ch["repository"]["files"][:200],
            releases=[
                {k: r[k] for k in ("id", "version", "state", "artifact_sha256", "notes")} for r in ch["releases"]
            ][:10],
            deployments=[
                {
                    k: d.get(k)
                    for k in ("id", "kind", "state", "environment", "environment_kind", "health", "artifact_sha256")
                }
                for d in ch["deployments"]
            ][:20],
            limitations=doc["limitations"],
        )
    finally:
        db.close()


class DiffInput(_Strict):
    path: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class DiffOutput(_Strict):
    path: str
    op: str
    diff: str
    truncated: bool


def delivery_read_diff(ctx: ToolContext, value: BaseModel) -> DiffOutput:
    from src.platform.artifacts import service as artifacts
    from src.quality import secrets as qsecrets

    assert isinstance(value, DiffInput)
    db = ctx.session_factory()
    try:
        case = _case(db, ctx)
        row = artifacts.get_for_project(db, case.project_id, (case.changeset or {}).get("artifact_id") or "")
        if row is None:
            raise ToolError("CHANGESET_MISSING", "The change set has not been computed yet.")
        try:
            doc = json.loads(artifacts.read(db, row).data)
        except artifacts.ArtifactIntegrityError:
            raise ToolError("CHANGESET_INTEGRITY_FAILED", "The change set failed verification.") from None
        entry = next((f for f in doc["files"] if f["path"] == value.path), None)
        if entry is None:
            raise ToolError("NOT_IN_CHANGESET", "That path is not part of the change set.")
        text = qsecrets.redact(doc.get("diffs", {}).get(value.path, ""))
        return DiffOutput(path=value.path, op=entry["op"], diff=text[:MAX_DIFF], truncated=len(text) > MAX_DIFF)
    finally:
        db.close()


DELIVERY_TOOLS = (
    ToolDefinition(
        "delivery.get_case",
        1,
        "The delivery case named in the input: verified source, quality gate, recovery provenance, eligibility "
        "checks, change-set files, releases, deployments with health, limitations. Read-only; no secrets.",
        NoInput,
        CaseOutput,
        frozenset({Permission.DELIVERY_READ}),
        delivery_case,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "delivery.read_diff",
        1,
        "The reviewable unified diff of one file in the change set (<= 24 KiB; secrets redacted). Read-only.",
        DiffInput,
        DiffOutput,
        frozenset({Permission.DELIVERY_READ}),
        delivery_read_diff,
        timeout_seconds=10,
    ),
)
