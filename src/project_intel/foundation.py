"""Version-bound project context and resolvable evidence over the existing graph."""

import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import Project, User
from src.platform.services.errors import NotFoundError

from .models import GraphEdge, GraphNode, ProjectAnalysis, RepositorySnapshot, SnapshotFile
from .source import SourceUnavailable, excerpt

SCHEMA_VERSION: Literal[1] = 1


class Capabilities(BaseModel):
    source: bool
    semantic_graph: bool
    runtime_observations: bool = False
    test_validation: bool = False


class VersionContext(BaseModel):
    version_id: str
    source_type: Literal["github", "archive", "website", "api", "combined"]
    manifest_sha256: str
    archive_sha256: str | None
    commit_sha: str | None
    ref: str | None
    repository_url: str | None
    created_at: datetime
    analysis_id: str | None
    analyzer_version: str | None
    analysis_status: str


class ProjectContext(BaseModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    account_id: str
    project_id: str
    project_name: str
    objective: str | None
    version: VersionContext
    capabilities: Capabilities


class SourceEvidence(BaseModel):
    category: Literal["source_confirmed"] = "source_confirmed"
    id: str
    project_id: str
    version_id: str
    analysis_id: str
    producer_version: str
    symbol_id: str
    declared_route: str | None = None
    file_id: str
    path: str
    sha256: str
    start_line: int
    end_line: int
    lines: list[str]


class SemanticEntity(BaseModel):
    id: str
    name: str
    kind: str
    path: str | None
    line: int | None


class SemanticRelationship(BaseModel):
    id: str
    kind: str
    source_id: str
    target_id: str
    method: str | None
    path: str | None
    line: int | None = Field(default=None, ge=1)


class SemanticView(BaseModel):
    version_id: str
    analysis_id: str
    entities: list[SemanticEntity]
    relationships: list[SemanticRelationship]
    truncated: bool


def scoped_version(db: Session, project: Project, version_id: str) -> RepositorySnapshot:
    row = db.get(RepositorySnapshot, version_id)
    if row is None or (row.project_id, row.organization_id) != (project.id, project.organization_id):
        raise NotFoundError("Version not found in this project.")
    return row


def resolve_context(db: Session, project: Project, user: User, version_id: str) -> ProjectContext:
    version = scoped_version(db, project, version_id)
    analysis = db.scalar(
        select(ProjectAnalysis)
        .where(
            ProjectAnalysis.snapshot_id == version.id,
            ProjectAnalysis.project_id == project.id,
            ProjectAnalysis.organization_id == project.organization_id,
        )
        .order_by((ProjectAnalysis.status == "ready").desc(), ProjectAnalysis.created_at.desc(), ProjectAnalysis.id)
        .limit(1)
    )
    has_source = db.scalar(
        select(SnapshotFile.id)
        .where(SnapshotFile.snapshot_id == version.id, SnapshotFile.content_status == "stored")
        .limit(1)
    )
    return ProjectContext(
        account_id=user.id,
        project_id=project.id,
        project_name=project.name,
        objective=project.description,
        version=VersionContext(
            version_id=version.id,
            source_type=version.source_type,
            manifest_sha256=version.manifest_sha256,
            archive_sha256=version.archive_sha256,
            commit_sha=version.commit_sha if version.source_type == "github" else None,
            ref=version.ref,
            repository_url=version.repository_url,
            created_at=version.created_at,
            analysis_id=analysis.id if analysis else None,
            analyzer_version=analysis.analyzer_version if analysis else None,
            analysis_status=analysis.status if analysis else "unavailable",
        ),
        capabilities=Capabilities(
            source=has_source is not None, semantic_graph=bool(analysis and analysis.status == "ready")
        ),
    )


def scoped_analysis(db: Session, project: Project, version_id: str, analysis_id: str) -> ProjectAnalysis:
    scoped_version(db, project, version_id)
    row = db.get(ProjectAnalysis, analysis_id)
    if row is None or (row.project_id, row.organization_id, row.snapshot_id, row.status) != (
        project.id,
        project.organization_id,
        version_id,
        "ready",
    ):
        raise NotFoundError("Completed analysis not found for this version.")
    return row


def semantic_view(db: Session, analysis: ProjectAnalysis, limit: int) -> SemanticView:
    nodes = list(
        db.scalars(
            select(GraphNode)
            .where(GraphNode.analysis_id == analysis.id)
            .order_by(GraphNode.path.is_(None), GraphNode.path, GraphNode.line_start, GraphNode.node_id)
            .limit(limit + 1)
        )
    )
    selected = nodes[:limit]
    ids = [node.node_id for node in selected]
    edges = list(
        db.scalars(
            select(GraphEdge)
            .where(GraphEdge.analysis_id == analysis.id, GraphEdge.source_id.in_(ids), GraphEdge.target_id.in_(ids))
            .order_by(GraphEdge.edge_id)
            .limit(401)
        )
    )
    return SemanticView(
        version_id=analysis.snapshot_id,
        analysis_id=analysis.id,
        entities=[
            SemanticEntity(id=n.node_id, name=n.name, kind=n.kind, path=n.path, line=n.line_start) for n in selected
        ],
        relationships=[
            SemanticRelationship(
                id=e.edge_id,
                kind=e.kind,
                source_id=e.source_id,
                target_id=e.target_id,
                method=e.evidence.get("method"),
                path=e.evidence.get("path"),
                line=e.evidence.get("line"),
            )
            for e in edges[:400]
        ],
        truncated=len(nodes) > limit or len(edges) > 400,
    )


def source_evidence(db: Session, project: Project, analysis: ProjectAnalysis, symbol_id: str) -> SourceEvidence:
    # The caller resolves the analysis against the authorized project and immutable version first.
    symbol = db.get(GraphNode, (analysis.id, symbol_id))
    if symbol is None or not symbol.path:
        raise NotFoundError("Source symbol not found in this analysis.")
    file = db.scalar(
        select(SnapshotFile).where(SnapshotFile.snapshot_id == analysis.snapshot_id, SnapshotFile.path == symbol.path)
    )
    if file is None:
        raise NotFoundError("Source file not found in this version.")
    declaration = symbol.line_start or 1
    if declaration < 1:
        raise SourceUnavailable(409, "invalid_source_range", "The source has no verifiable lines for this symbol.")
    start = (
        max(1, declaration - 4)
        if file.language == "python" and symbol.kind in {"endpoint", "function"}
        else declaration
    )
    source = excerpt(db, project, analysis.snapshot_id, file.path, start)
    if declaration > source["total_lines"]:
        raise SourceUnavailable(409, "invalid_source_range", "The source has no verifiable lines for this symbol.")
    first_line = declaration
    while first_line > start and source["lines"][first_line - start - 1].lstrip().startswith("@"):
        first_line -= 1
    end = min(symbol.line_end or declaration + 11, first_line + 11, source["total_lines"])
    lines = source["lines"][first_line - start : end - start + 1]
    start = first_line
    if start < 1 or end < start:
        raise SourceUnavailable(409, "invalid_source_range", "The source has no verifiable lines for this symbol.")
    identity = [
        project.id,
        analysis.snapshot_id,
        analysis.id,
        analysis.analyzer_version,
        symbol_id,
        file.id,
        file.path,
        source["sha256"],
        start,
        end,
    ]
    return SourceEvidence(
        id=hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
        project_id=project.id,
        version_id=analysis.snapshot_id,
        analysis_id=analysis.id,
        producer_version=analysis.analyzer_version,
        symbol_id=symbol_id,
        declared_route=(
            symbol.name
            if symbol.kind == "endpoint"
            and symbol.attrs.get("framework") in {"fastapi", "flask"}
            and symbol.attrs.get("support") == "full"
            else None
        ),
        file_id=file.id,
        path=file.path,
        sha256=source["sha256"],
        start_line=start,
        end_line=end,
        lines=lines,
    )
