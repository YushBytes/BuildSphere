"""
Built-in agent tools (Phase 4). Trusted platform code, not agent code: the
model only supplies JSON input, which the runtime validates and authorizes
first (src/agents/policy.py).

Every query is scoped by the execution context: the project id set by Boom,
the approved snapshot bound to the run (version AND hash re-checked), and
the artifact ids granted at submission. Outputs are compact and bounded.
No tool runs commands, touches the network, reads credentials or modifies
project files.
"""

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.agents.contracts import Permission, ToolDefinition, ToolError
from src.agents.engine import ToolContext
from src.agents.registry import ToolRegistry
from src.intelligence.contracts import ProjectSpecification, canonical_bytes, sha256_hex
from src.intelligence.errors import ArtifactNotFound
from src.intelligence.service import IntelligenceService
from src.platform.artifacts import service as artifacts
from src.platform.artifacts.models import Artifact
from src.platform.models import Project

MAX_TEXT = 300


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _clip(value: str | None, n: int = MAX_TEXT) -> str | None:
    return None if value is None else (value if len(value) <= n else value[: n - 1] + "…")


def _project(db: Session, ctx: ToolContext) -> Project:
    project = db.get(Project, ctx.agent.project_id)
    if project is None or project.organization_id != ctx.agent.organization_id:
        raise ToolError("PROJECT_NOT_FOUND", "The project is not available.")
    return project


# ── project.get_metadata ────────────────────────────────────────────────────


class NoInput(_Strict):
    pass


class ProjectMetadata(_Strict):
    project_id: str
    name: str
    description: str | None
    status: str


def get_metadata(ctx: ToolContext, _: BaseModel) -> ProjectMetadata:
    db = ctx.session_factory()
    try:
        p = _project(db, ctx)
        status = p.status.value if hasattr(p.status, "value") else str(p.status)
        return ProjectMetadata(project_id=p.id, name=p.name, description=_clip(p.description, 2000), status=status)
    finally:
        db.close()


# ── specification.get_section ───────────────────────────────────────────────

Section = Literal[
    "summary", "requirements", "features", "user_stories", "architecture", "technology", "feasibility", "clarifications"
]


class SectionInput(_Strict):
    section: Section
    offset: int = Field(default=0, ge=0, le=10_000)
    limit: int = Field(default=50, ge=1, le=100)


class SectionOutput(_Strict):
    snapshot_version: int
    snapshot_sha256: str
    section: str
    total: int
    offset: int
    items: list[dict[str, Any]]


def _approved_spec(db: Session, ctx: ToolContext) -> ProjectSpecification:
    if ctx.agent.snapshot is None:
        raise ToolError("NO_SNAPSHOT", "No approved specification snapshot is bound to this execution.")
    project = _project(db, ctx)
    svc = IntelligenceService(db)
    try:
        row = svc.artifact_version(project, "specification", ctx.agent.snapshot.version)
    except ArtifactNotFound:
        raise ToolError("SNAPSHOT_NOT_FOUND", "The bound snapshot no longer exists.") from None
    if row.content_sha256 != ctx.agent.snapshot.sha256 or not svc.verify_snapshot_integrity(row):
        raise ToolError("SNAPSHOT_MISMATCH", "The stored snapshot does not match the one bound to this execution.")
    return ProjectSpecification.model_validate(row.content)


def _items(spec: ProjectSpecification, section: str) -> list[dict[str, Any]]:
    rs, arch = spec.requirements, spec.architecture
    if section == "summary":
        return [
            {
                "summary": _clip(rs.summary if rs else None, 2000),
                "validation": spec.validation.status,
                "ready_for_planning": spec.validation.ready_for_planning,
                "assumptions": [_clip(a.statement) for a in spec.assumptions][:30],
            }
        ]
    if section == "requirements" and rs:
        return [
            {
                "id": r.id,
                "type": r.type,
                "priority": r.priority,
                "title": r.title,
                "origin": r.origin,
                "description": _clip(r.description),
                "category": r.category,
                "acceptance_criteria": [_clip(c, 200) for c in r.acceptance_criteria][:5],
            }
            for r in rs.requirements
        ]
    if section == "features" and rs:
        return [
            {"id": f.id, "name": f.name, "category": f.category, "requirement_ids": f.requirement_ids}
            for f in rs.features
        ]
    if section == "user_stories" and rs:
        return [
            {
                "id": s.id,
                "role_id": s.role_id,
                "goal": _clip(s.goal),
                "priority": s.priority,
                "requirement_ids": s.requirement_ids,
            }
            for s in rs.user_stories
        ]
    if section == "architecture" and arch:
        return [
            {
                "id": c.id,
                "name": c.name,
                "kind": c.kind,
                "responsibility": _clip(c.responsibility),
                "technologies": c.technologies,
                "requirement_ids": c.requirement_ids,
                "depends_on": c.depends_on,
            }
            for c in arch.components
        ] + [{"style": arch.style, "overview": _clip(arch.overview, 1000)}]
    if section == "technology" and spec.technology:
        return [_compact(spec.technology.model_dump(mode="json"))]
    if section == "feasibility" and spec.feasibility:
        return [_compact(spec.feasibility.model_dump(mode="json"))]
    if section == "clarifications":
        return [
            {
                "id": c.id,
                "question": _clip(c.question),
                "status": c.status,
                "blocks_architecture": c.blocks_architecture,
                "answer": _clip(c.answer),
                "assumption": _clip(c.assumption),
            }
            for c in spec.clarifications
        ]
    return []


def _compact(value: Any, depth: int = 0) -> Any:
    """Bounded projection of a nested section: long strings clipped, long lists cut."""
    if isinstance(value, dict):
        return {k: _compact(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_compact(v, depth + 1) for v in value[:20]]
    if isinstance(value, str):
        return _clip(value, 240)
    return value


def get_section(ctx: ToolContext, value: BaseModel) -> SectionOutput:
    assert isinstance(value, SectionInput)
    db = ctx.session_factory()
    try:
        spec = _approved_spec(db, ctx)
        items = _items(spec, value.section)
        snap = ctx.agent.snapshot
        assert snap is not None
        return SectionOutput(
            snapshot_version=snap.version,
            snapshot_sha256=snap.sha256,
            section=value.section,
            total=len(items),
            offset=value.offset,
            items=items[value.offset : value.offset + value.limit],
        )
    finally:
        db.close()


# ── plan.get_engineering_plan ───────────────────────────────────────────────


class PlanOutput(_Strict):
    artifact_id: str
    plan_sha256: str
    specification_version: int
    workstreams: list[dict[str, Any]]
    unassigned_requirements: list[str]
    summary: dict[str, Any]


def get_engineering_plan(ctx: ToolContext, _: BaseModel) -> PlanOutput:
    if ctx.agent.snapshot is None:
        raise ToolError("NO_SNAPSHOT", "No approved specification snapshot is bound to this execution.")
    db = ctx.session_factory()
    try:
        _project(db, ctx)
        rows = db.execute(
            select(Artifact)
            .where(
                Artifact.project_id == ctx.agent.project_id,
                Artifact.artifact_type == "engineering_plan",
            )
            .order_by(Artifact.created_at.desc())
        ).scalars()
        row = next(
            (a for a in rows if (a.metadata_json or {}).get("specification_version") == ctx.agent.snapshot.version),
            None,
        )
        if row is None:
            raise ToolError("PLAN_NOT_FOUND", "No deterministic plan exists for this snapshot; start a planning run.")
        try:
            plan = json.loads(artifacts.read(db, row).data)
        except artifacts.ArtifactIntegrityError:
            raise ToolError("PLAN_INTEGRITY_FAILED", "The stored plan failed integrity verification.") from None
        if plan.get("specification", {}).get("sha256") != ctx.agent.snapshot.sha256:
            raise ToolError("PLAN_SNAPSHOT_MISMATCH", "The plan was built from a different snapshot.")
        workstreams = [
            {
                "id": w["id"],
                "component_id": w["component_id"],
                "name": w["name"],
                "kind": w["kind"],
                "depends_on_components": w["depends_on_components"],
                "requirements": [r["id"] for r in w["requirements"]],
            }
            for w in plan["workstreams"]
        ]
        return PlanOutput(
            artifact_id=row.id,
            plan_sha256=plan["plan_sha256"],
            specification_version=ctx.agent.snapshot.version,
            workstreams=workstreams,
            unassigned_requirements=plan["unassigned_requirements"],
            summary=plan["summary"],
        )
    finally:
        db.close()


# ── artifacts.read ──────────────────────────────────────────────────────────


class ArtifactReadInput(_Strict):
    artifact_id: Annotated[str, StringConstraints(min_length=1, max_length=36)]


class ArtifactReadOutput(_Strict):
    artifact_id: str
    artifact_type: str
    name: str
    sha256: str
    content: Any


def read_artifact(ctx: ToolContext, value: BaseModel) -> ArtifactReadOutput:
    assert isinstance(value, ArtifactReadInput)
    if value.artifact_id not in ctx.agent.artifact_ids:
        raise ToolError("ARTIFACT_NOT_GRANTED", "That artifact was not granted to this execution.")
    db = ctx.session_factory()
    try:
        row = artifacts.get_for_project(db, ctx.agent.project_id, value.artifact_id)
        if row is None:
            raise ToolError("ARTIFACT_NOT_FOUND", "Artifact not found.")
        if not (row.media_type.startswith("text/") or row.media_type == "application/json") or row.size_bytes > 32_768:
            raise ToolError("ARTIFACT_NOT_READABLE", "Only text or JSON artifacts up to 32 KiB can be read.")
        try:
            data = artifacts.read(db, row).data.decode("utf-8")
        except (artifacts.ArtifactIntegrityError, UnicodeDecodeError):
            raise ToolError("ARTIFACT_INTEGRITY_FAILED", "The artifact failed integrity verification.") from None
        content: Any = json.loads(data) if row.media_type == "application/json" else data
        return ArtifactReadOutput(
            artifact_id=row.id, artifact_type=row.artifact_type, name=row.name, sha256=row.sha256, content=content
        )
    finally:
        db.close()


# ── plan.propose_changes (mutating; requires approval) ──────────────────────


class ProposedChange(_Strict):
    workstream_id: Annotated[str, StringConstraints(pattern=r"^WS-\d{3}$")] | None = None
    kind: Literal["add_task", "split", "reorder", "risk_note", "dependency_note"]
    description: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    requirement_refs: list[Annotated[str, StringConstraints(max_length=20)]] = Field(
        default_factory=list, max_length=20
    )


class ProposalInput(_Strict):
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    changes: list[ProposedChange] = Field(min_length=1, max_length=40)


class ProposalOutput(_Strict):
    artifact_id: str
    sha256: str
    status: Literal["proposed"]
    applied: Literal[False]


def propose_changes(ctx: ToolContext, value: BaseModel) -> ProposalOutput:
    assert isinstance(value, ProposalInput)
    snap = ctx.agent.snapshot
    if snap is None:
        raise ToolError("NO_SNAPSHOT", "No approved specification snapshot is bound to this execution.")
    document = {
        "schema": "buildsphere.plan-change-proposal/1",
        "status": "proposed",
        "applied": False,
        "project_id": ctx.agent.project_id,
        "specification": {"version": snap.version, "sha256": snap.sha256},
        "agent": f"{ctx.agent.agent_id}@{ctx.agent.agent_version}",
        "execution_id": ctx.agent.execution_id,
        "title": value.title,
        "changes": [c.model_dump(mode="json") for c in value.changes],
    }
    db = ctx.session_factory()
    try:
        _project(db, ctx)
        digest = sha256_hex(document)[:16]
        # Keyed by task + content: re-running the same approved call never creates a second record.
        row = artifacts.register(
            db,
            organization_id=ctx.agent.organization_id,
            project_id=ctx.agent.project_id,
            artifact_type="plan_change_proposal",
            name=f"plan-change-proposal-{digest}.json",
            data=canonical_bytes(document),
            media_type="application/json",
            run_id=ctx.agent.run_id,
            task_id=ctx.agent.task_id,
            attempt_number=ctx.agent.attempt_number,
            metadata={"status": "proposed", "applied": False, "specification_version": snap.version},
            created_by=ctx.agent.created_by,
        )
        db.commit()
        return ProposalOutput(artifact_id=row.id, sha256=row.sha256, status="proposed", applied=False)
    finally:
        db.close()


BUILTIN_TOOLS = (
    ToolDefinition(
        "project.get_metadata",
        1,
        "Name, description and status of this project.",
        NoInput,
        ProjectMetadata,
        frozenset({Permission.READ_PROJECT_METADATA}),
        get_metadata,
        timeout_seconds=5,
    ),
    ToolDefinition(
        "specification.get_section",
        1,
        "One section of the approved specification snapshot bound to this execution (paginated).",
        SectionInput,
        SectionOutput,
        frozenset({Permission.READ_SPECIFICATION}),
        get_section,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "plan.get_engineering_plan",
        1,
        "The authoritative deterministic engineering plan built from the bound snapshot.",
        NoInput,
        PlanOutput,
        frozenset({Permission.READ_ARTIFACTS}),
        get_engineering_plan,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "artifacts.read",
        1,
        "Read a text/JSON artifact granted to this execution (≤ 32 KiB).",
        ArtifactReadInput,
        ArtifactReadOutput,
        frozenset({Permission.READ_ARTIFACTS}),
        read_artifact,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "plan.propose_changes",
        1,
        "Record a plan change PROPOSAL as an artifact. Requires a person's approval; never modifies "
        "the deterministic plan.",
        ProposalInput,
        ProposalOutput,
        frozenset({Permission.WRITE_ARTIFACTS}),
        propose_changes,
        requires_approval=True,
        mutating=True,
        timeout_seconds=15,
    ),
)


# ── Project Intelligence tools (Phase 5; read-only, permission repository.metadata.read) ──
# The analysis id comes from the agent's validated task input, never from the model; every query is
# re-scoped to the execution's project. Tools return structured analysis data only (no raw file
# contents), so README/comment text cannot reach the model as instructions.


def _analysis_for(db: Session, ctx: ToolContext) -> Any:
    from src.project_intel.models import ProjectAnalysis

    analysis_id = str(ctx.agent.input.get("analysis_id", ""))
    row = db.get(ProjectAnalysis, analysis_id)
    if row is None or row.project_id != ctx.agent.project_id or row.organization_id != ctx.agent.organization_id:
        raise ToolError("ANALYSIS_NOT_FOUND", "The repository analysis is not available to this execution.")
    if row.status != "ready":
        raise ToolError("ANALYSIS_NOT_READY", "The repository analysis has not finished.")
    return row


class RepoArchitectureOutput(_Strict):
    analysis_id: str
    snapshot_id: str
    technology_stack: list[dict[str, Any]]
    components: list[dict[str, Any]]
    entrypoints: list[dict[str, Any]]
    highest_fan_in: list[dict[str, Any]]
    cycles: list[list[str]]
    endpoints: int
    tables: list[str]
    unknowns: dict[str, Any]


def repo_architecture(ctx: ToolContext, _: BaseModel) -> RepoArchitectureOutput:
    db = ctx.session_factory()
    try:
        analysis = _analysis_for(db, ctx)
        row = artifacts.get_for_project(db, ctx.agent.project_id, (analysis.steps or {}).get("architecture", ""))
        if row is None:
            raise ToolError("REPORT_NOT_FOUND", "The architecture report is missing.")
        try:
            report = json.loads(artifacts.read(db, row).data)
        except artifacts.ArtifactIntegrityError:
            raise ToolError("REPORT_INTEGRITY_FAILED", "The architecture report failed verification.") from None
        return RepoArchitectureOutput(
            analysis_id=analysis.id,
            snapshot_id=analysis.snapshot_id,
            technology_stack=[
                {"name": s["name"], "role": s["role"], "evidence": [e["path"] for e in s["evidence"][:3]]}
                for s in report["technology_stack"]
            ],
            components=report["components"][:30],
            entrypoints=[
                {"kind": e["kind"], "file": e["file"], "line": e.get("line")} for e in report["entrypoints"][:20]
            ],
            highest_fan_in=report["coupling"]["highest_fan_in"][:10],
            cycles=report["coupling"]["cycles"][:10],
            endpoints=report["api_surface"]["endpoints"],
            tables=report["database"]["tables"][:100],
            unknowns={k: v for k, v in report["unknowns"].items() if k != "parse_failures"},
        )
    finally:
        db.close()


class FindingsInput(_Strict):
    severity: Literal["high", "medium", "low", "info"] | None = None
    limit: int = Field(default=30, ge=1, le=100)


class FindingsOutput(_Strict):
    analysis_id: str
    findings: list[dict[str, Any]]
    note: str


def repo_findings(ctx: ToolContext, value: BaseModel) -> FindingsOutput:
    from src.project_intel.models import Finding

    assert isinstance(value, FindingsInput)
    db = ctx.session_factory()
    try:
        analysis = _analysis_for(db, ctx)
        stmt = select(Finding).where(Finding.analysis_id == analysis.id)
        if value.severity:
            stmt = stmt.where(Finding.severity == value.severity)
        rows = db.execute(stmt.order_by(Finding.severity, Finding.finding_id).limit(value.limit)).scalars()
        return FindingsOutput(
            analysis_id=analysis.id,
            findings=[
                {
                    "id": f.finding_id,
                    "rule": f.rule,
                    "severity": f.severity,
                    "confidence": f.confidence,
                    "title": f.title,
                    "evidence": [{"path": e.get("path"), "line": e.get("line")} for e in f.evidence[:5]],
                }
                for f in rows
            ],
            note="Static indicators, not confirmed vulnerabilities.",
        )
    finally:
        db.close()


class GraphSearchInput(_Strict):
    query: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    kinds: list[
        Literal["file", "module", "class", "function", "endpoint", "table", "dependency", "component", "directory"]
    ] = Field(default_factory=list, max_length=9)
    limit: int = Field(default=25, ge=1, le=100)


class GraphSearchOutput(_Strict):
    analysis_id: str
    nodes: list[dict[str, Any]]
    total: int


def repo_graph_search(ctx: ToolContext, value: BaseModel) -> GraphSearchOutput:
    from src.project_intel import graph as pi_graph

    assert isinstance(value, GraphSearchInput)
    db = ctx.session_factory()
    try:
        analysis = _analysis_for(db, ctx)
        nodes, total = pi_graph.query_nodes(
            db, analysis.id, kinds=list(value.kinds) or None, search=value.query, limit=value.limit, offset=0
        )
        return GraphSearchOutput(
            analysis_id=analysis.id,
            total=total,
            nodes=[
                {"id": n["id"], "kind": n["kind"], "name": n["name"], "path": n["path"], "line_start": n["line_start"]}
                for n in nodes
            ],
        )
    finally:
        db.close()


REPOSITORY_TOOLS = (
    ToolDefinition(
        "repository.get_architecture",
        1,
        "Architecture summary of the repository analysis bound to this execution (stack, components, "
        "entrypoints, coupling, unknowns).",
        NoInput,
        RepoArchitectureOutput,
        frozenset({Permission.READ_REPOSITORY_METADATA}),
        repo_architecture,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "repository.list_findings",
        1,
        "Static technical-debt and security indicators with evidence.",
        FindingsInput,
        FindingsOutput,
        frozenset({Permission.READ_REPOSITORY_METADATA}),
        repo_findings,
        timeout_seconds=10,
    ),
    ToolDefinition(
        "repository.search_graph",
        1,
        "Search the Project X-Ray graph by name or path.",
        GraphSearchInput,
        GraphSearchOutput,
        frozenset({Permission.READ_REPOSITORY_METADATA}),
        repo_graph_search,
        timeout_seconds=10,
    ),
)


def build_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    from .delivery_tools import DELIVERY_TOOLS
    from .quality_tools import QUALITY_TOOLS
    from .recovery_tools import RECOVERY_TOOLS
    from .sandbox_tools import SANDBOX_TOOLS

    for tool in (*BUILTIN_TOOLS, *REPOSITORY_TOOLS, *SANDBOX_TOOLS, *QUALITY_TOOLS, *RECOVERY_TOOLS, *DELIVERY_TOOLS):
        registry.register(tool)
    return registry
