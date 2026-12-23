"""Bounded, source-version-specific teaching views over existing intelligence.

This is a projection, not a second knowledge graph or a runtime trace. Source
references are existing graph identities; the shared evidence resolver verifies
their bytes/ranges on access and before inference.
"""

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from src.platform.artifacts import service as artifacts
from src.platform.models import Project
from src.platform.services.errors import NotFoundError
from src.quality.secrets import redact

from .analyzers import ANALYZER_VERSION
from .architecture import component_of
from .foundation import SourceEvidence, source_evidence
from .models import GraphEdge, GraphNode, ProjectAnalysis, RepositorySnapshot, SnapshotFile
from .source import SourceUnavailable, excerpt

SCHEMA_VERSION = 1
PROMPT_VERSION = 5
Level = Literal["beginner", "developer", "advanced"]
Purpose = Literal["source", "overview", "technology", "feature", "workflow", "lesson", "interview"]


class Reference(BaseModel):
    symbol_id: str
    path: str
    line: int | None = None


class Step(BaseModel):
    id: str
    title: str
    explanation: str
    entity_id: str | None = None
    evidence: list[Reference] = Field(default_factory=list)
    classification: Literal["source_fact", "derived", "heuristic", "unknown"]
    relationship_id: str | None = None
    source_id: str | None = None
    target_id: str | None = None
    relationship_kind: str | None = None
    uncertainty: str = "Static source does not establish runtime execution order."


class Topic(BaseModel):
    id: str
    title: str
    category: str
    basis: str
    description: str
    evidence: list[Reference] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)
    limitations: str


class Understanding(BaseModel):
    schema_version: int = SCHEMA_VERSION
    version_id: str
    analysis_id: str
    analyzer_version: str
    analysis_current: bool
    source_type: str
    source_scope: str
    objective: str | None
    topics: list[Topic]
    counts: dict[str, int]
    coverage: dict[str, Any]
    unknowns: list[str]
    excerpt: bool


def report(db: Session, project: Project, analysis: ProjectAnalysis, step: str) -> dict[str, Any]:
    """Only hash-verified, scoped JSON reports from the selected analysis."""
    artifact_id = analysis.steps.get(step)
    row = artifacts.get_for_project(db, project.id, artifact_id) if artifact_id else None
    if row is None or row.organization_id != project.organization_id:
        raise NotFoundError("The selected analysis report is unavailable.")
    if (
        row.metadata_json.get("snapshot_id") != analysis.snapshot_id
        or row.metadata_json.get("analyzer_version") != analysis.analyzer_version
        or row.metadata_json.get("step") != step
        or row.artifact_type != f"repository_{step}"
    ):
        raise SourceUnavailable(409, "report_scope_mismatch", "The report does not belong to the selected source.")
    try:
        payload = json.loads(artifacts.read(db, row).data)
    except (artifacts.ArtifactError, ValueError, UnicodeError):
        raise SourceUnavailable(
            409, "report_integrity_failed", "The selected analysis report could not be verified."
        ) from None
    if not isinstance(payload, dict):
        raise SourceUnavailable(409, "report_invalid", "The selected analysis report is invalid.")
    return payload


def reference(node: GraphNode) -> Reference:
    return Reference(symbol_id=node.node_id, path=redact(node.path or ""), line=node.line_start)


def documentation(
    db: Session, project: Project, analysis: ProjectAnalysis, node: GraphNode
) -> tuple[Reference, dict | None]:
    """Locate bounded literal README prose rather than interpret logos/badges as purpose."""
    from .explanation import instruction_like

    ref = reference(node)
    try:
        source = excerpt(db, project, analysis.snapshot_id, node.path or "", 1)
    except (SourceUnavailable, NotFoundError):
        return ref, None
    lines = source["lines"]
    fenced = False
    for index, line in enumerate(lines):
        value = line.strip()
        if value.startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        if (
            len(value) < 20
            or value.startswith(("<", "#", "![", "[![", "```", "~~~"))
            or re.match(r"^\[[^\]]+\]:", value)
            or instruction_like(value)
        ):
            continue
        selected = []
        for text in lines[index : index + 4]:
            if not text.strip() or text.lstrip().startswith(("<", "#")) or instruction_like(text):
                break
            selected.append(text)
        if selected:
            text = "\n".join(selected)
            return ref.model_copy(update={"line": index + 1}), {
                "path": ref.path,
                "line": index + 1,
                "text": text[:600],
                "truncated": len(text) > 600,
                "basis": "untrusted documentation, not implementation proof",
                "sha256": source["sha256"],
            }
    return ref, None


_CUES = {
    "branch": "A condition selects between paths.",
    "async": "This function is declared async.",
    "await": "An await expression can pause this function.",
    "model": "A method name suggests model work. Check the receiver before assuming this.",
    "storage": "A method name suggests data access. Check the receiver before assuming this.",
}
_RELATIONS = {
    "CALLS": "calls",
    "IMPORTS": "imports",
    "EXPOSES": "declares",
    "IMPLEMENTS": "implements",
    "READS_FROM": "reads from",
    "WRITES_TO": "writes to",
    "REFERENCES": "references",
    "DEPENDS_ON": "depends on",
}


def _feature(node: GraphNode, edges: list[GraphEdge], nodes: dict[str, GraphNode]) -> Topic:
    ref = reference(node)
    cues = node.attrs.get("teaching_signals", {})
    signals = [
        {"kind": kind, "line": line, "label": _CUES[kind]}
        for kind, line in cues.items()
        if kind in _CUES and isinstance(line, int) and (node.line_start or 1) <= line <= (node.line_end or 0)
    ]
    signals.sort(key=lambda item: (item["line"], item["kind"]))
    steps = [
        Step(
            id=node.node_id,
            title=redact(node.name),
            entity_id=node.node_id,
            explanation=f"Inspect the extracted {node.kind} declaration in {ref.path}.",
            evidence=[ref],
            classification="heuristic" if node.attrs.get("support") == "heuristic" else "source_fact",
        )
    ]
    queue = [(node.node_id, 0)]
    visited = {node.node_id}
    candidates: list[tuple[str, GraphEdge, str]] = []
    while queue and len(candidates) < 4:
        current, depth = queue.pop(0)
        if depth >= 2:
            continue
        for edge in edges:
            if current not in {edge.source_id, edge.target_id}:
                continue
            other_id = edge.target_id if edge.source_id == current else edge.source_id
            if other_id in visited:
                continue
            visited.add(other_id)
            candidates.append((current, edge, other_id))
            queue.append((other_id, depth + 1))
            if len(candidates) == 4:
                break
    for current, edge, other_id in candidates:
        other = nodes.get(other_id)
        if other is None or not other.path:
            continue
        origin = nodes.get(current, node)
        source_ref = reference(origin)
        target_ref = reference(other)
        if (
            edge.source_id == origin.node_id
            and edge.evidence.get("path") == origin.path
            and isinstance(edge.evidence.get("line"), int)
        ):
            source_ref = source_ref.model_copy(update={"line": edge.evidence["line"]})
        if (
            edge.source_id == other.node_id
            and edge.evidence.get("path") == other.path
            and isinstance(edge.evidence.get("line"), int)
        ):
            target_ref = target_ref.model_copy(update={"line": edge.evidence["line"]})
        start, end = (origin, other) if edge.source_id == current else (other, origin)
        verb = _RELATIONS.get(edge.kind, "relates to")
        steps.append(
            Step(
                id=edge.edge_id,
                title=redact(other.name),
                entity_id=other.node_id,
                explanation=f"{redact(start.name)} {verb} {redact(end.name)} ({edge.kind}).",
                source_id=edge.source_id,
                target_id=edge.target_id,
                relationship_kind=edge.kind,
                evidence=[source_ref, target_ref],
                relationship_id=edge.edge_id,
                classification="heuristic" if edge.evidence.get("method") == "heuristic_regex" else "derived",
                uncertainty=f"Producer: {edge.evidence.get('method', 'unknown')}. Not a runtime trace.",
            )
        )
        if len(steps) >= 5:
            break
    steps.append(
        Step(
            id=f"{node.node_id}:unknown",
            title="What the source cannot establish",
            explanation="Runtime reachability, execution order and external service state need separate verification.",
            classification="unknown",
        )
    )
    descriptions = {
        "endpoint": f"Look here for the declared {redact(node.name)} request in {ref.path}.",
        "function": f"Start with the {redact(node.name)} function in {ref.path}.",
        "class": f"The {redact(node.name)} class groups related definitions in {ref.path}.",
        "table": f"The {redact(node.name)} table is declared in {ref.path}.",
    }
    return Topic(
        id=f"feature:{node.node_id}",
        title=f"{redact(node.name)} ({ref.path})" if node.kind == "endpoint" else redact(node.name),
        category="feature",
        basis="heuristic extraction" if node.attrs.get("support") == "heuristic" else "extracted declaration",
        description=descriptions.get(node.kind, f"Inspect this declaration in {ref.path}."),
        evidence=[ref],
        steps=steps,
        details={
            "kind": node.kind,
            "signals": signals,
            "support": node.attrs.get("support"),
            "request_model": node.attrs.get("request_model"),
            "response_model": node.attrs.get("response_model"),
        },
        limitations="A feature candidate, not proof of a complete user-facing feature. Dynamic behavior is unresolved.",
    )


def build(db: Session, project: Project, analysis: ProjectAnalysis) -> Understanding:
    snapshot = db.get(RepositorySnapshot, analysis.snapshot_id)
    if (
        analysis.project_id != project.id
        or analysis.organization_id != project.organization_id
        or snapshot is None
        or snapshot.project_id != project.id
        or snapshot.organization_id != project.organization_id
    ):
        raise NotFoundError("The selected source version is unavailable.")
    architecture = report(db, project, analysis, "architecture")
    dependencies = report(db, project, analysis, "dependencies")
    entry_paths = {item["file"] for item in architecture.get("entrypoints", []) if "file" in item}
    entry_paths.update(item["file"] for item in architecture.get("entry_points", []) if "file" in item)
    technology_paths = {
        item["path"]
        for tech in architecture.get("technology_stack", [])[:24]
        for item in tech.get("evidence", [])[:5]
        if "path" in item
    }
    important_paths = (
        entry_paths
        | technology_paths
        | {item["path"] for item in architecture.get("coupling", {}).get("highest_fan_in", [])[:10] if "path" in item}
    )
    file_rows = list(
        db.scalars(
            select(SnapshotFile)
            .where(SnapshotFile.snapshot_id == analysis.snapshot_id)
            .order_by(
                case(
                    (SnapshotFile.path.in_(important_paths), 0),
                    (func.lower(SnapshotFile.path).like("%readme%"), 1),
                    (SnapshotFile.category.in_(["dependencies", "configuration", "infrastructure"]), 2),
                    (SnapshotFile.category == "test", 4),
                    else_=3,
                ),
                SnapshotFile.path,
            )
            .limit(80)
        )
    )
    file_nodes = list(
        db.scalars(
            select(GraphNode).where(
                GraphNode.analysis_id == analysis.id,
                GraphNode.kind == "file",
                GraphNode.path.in_({file.path for file in file_rows} | technology_paths),
            )
        )
    )
    by_path = {node.path: node for node in file_nodes}
    # A large router must not displace every other part of the application.
    # Rank declarations within their own file before applying the global cap.
    endpoint = GraphNode.kind == "endpoint"
    per_file = func.row_number().over(
        partition_by=GraphNode.path,
        order_by=(
            case((endpoint & GraphNode.name.startswith("POST "), 0), (endpoint, 1), else_=2),
            GraphNode.line_start,
            GraphNode.node_id,
        ),
    )
    candidates = list(
        db.scalars(
            select(GraphNode)
            .where(
                GraphNode.analysis_id == analysis.id,
                GraphNode.kind.in_(["endpoint", "function", "class", "table"]),
                GraphNode.path.is_not(None),
            )
            .order_by(
                case(
                    (
                        or_(
                            GraphNode.path.startswith("tests/"),
                            GraphNode.path.contains("/tests/"),
                            GraphNode.path.startswith("test/"),
                            GraphNode.path.contains("/test/"),
                            GraphNode.path.startswith("examples/"),
                            GraphNode.path.contains("/examples/"),
                        ),
                        1,
                    ),
                    else_=0,
                ),
                case((endpoint & (per_file <= 2), 0), (GraphNode.path.in_(entry_paths), 1), else_=2),
                per_file,
                GraphNode.path,
                GraphNode.line_start,
                GraphNode.node_id,
            )
            .limit(24)
        )
    )
    ids = [node.node_id for node in candidates]
    edges = list(
        db.scalars(
            select(GraphEdge)
            .where(
                GraphEdge.analysis_id == analysis.id,
                GraphEdge.kind.in_(
                    ["CALLS", "IMPORTS", "IMPLEMENTS", "EXPOSES", "READS_FROM", "WRITES_TO", "REFERENCES", "DEPENDS_ON"]
                ),
                or_(GraphEdge.source_id.in_(ids), GraphEdge.target_id.in_(ids)),
            )
            .order_by(GraphEdge.edge_id)
            .limit(241)
        )
    )
    neighbor_ids = {value for edge in edges[:240] for value in [edge.source_id, edge.target_id]}
    second_ring = list(
        db.scalars(
            select(GraphEdge)
            .where(
                GraphEdge.analysis_id == analysis.id,
                GraphEdge.kind.in_(
                    ["CALLS", "IMPORTS", "IMPLEMENTS", "EXPOSES", "READS_FROM", "WRITES_TO", "REFERENCES"]
                ),
                or_(GraphEdge.source_id.in_(neighbor_ids), GraphEdge.target_id.in_(neighbor_ids)),
            )
            .order_by(case((GraphEdge.kind == "CALLS", 0), else_=1), GraphEdge.edge_id)
            .limit(240)
        )
    )
    edge_pool = list({edge.edge_id: edge for edge in [*edges[:240], *second_ring]}.values())
    edge_pool.sort(key=lambda edge: (edge.kind != "CALLS", edge.kind != "IMPLEMENTS", edge.edge_id))
    neighbor_ids = {value for edge in edge_pool for value in [edge.source_id, edge.target_id]}
    neighbors = list(
        db.scalars(select(GraphNode).where(GraphNode.analysis_id == analysis.id, GraphNode.node_id.in_(neighbor_ids)))
    )
    nodes = {node.node_id: node for node in [*candidates, *neighbors]}
    topics: list[Topic] = []
    readmes = [node for node in file_nodes if (node.path or "").rsplit("/", 1)[-1].lower().startswith("readme")]
    readmes.sort(key=lambda node: ((node.path or "").count("/"), node.path or ""))
    documents = [documentation(db, project, analysis, node) for node in readmes[:2]]
    if documents and documents[0][1] and "/" not in documents[0][0].path:
        # Keep nested package or documentation-index descriptions out of the root overview.
        documents = documents[:1]
    overview_refs = [ref for ref, _ in documents] or [reference(node) for node in candidates[:3]]
    intro = "Purpose and intended users remain unknown without reliable documentation."
    if any(item for _, item in documents):
        intro = "The README describes the project below. Check its claims against the source."
    elif not documents and candidates:
        first = candidates[0]
        intro = f"Start with {redact(first.name)} in {redact(first.path or '')}. {intro}"
    topics.append(
        Topic(
            id="overview",
            title="What this project does",
            category="overview",
            basis="documentation and source inventory",
            description=intro,
            evidence=overview_refs,
            details={
                "languages": architecture.get("overview", {}).get("languages", [])[:15],
                "source_type": "static source",
                "documentation_is_implementation_proof": False,
                "documentation_excerpts": [item for _, item in documents if item],
            },
            limitations="README claims and repository names do not prove implemented functionality.",
        )
    )
    for component in architecture.get("components", [])[:12]:
        name = str(component["name"])
        examples = [node for node in file_nodes if node.path and component_of(node.path) == name][:3]
        topics.append(
            Topic(
                id=f"architecture:{name}",
                title=redact(name),
                category="architecture",
                basis="inventory grouping",
                description=f"This source group contains {component['files']} inventoried files.",
                evidence=[reference(n) for n in examples],
                details={"possible_layer": component.get("layer"), "layer_basis": "directory naming inference"},
                limitations="Directory names suggest organization; they do not prove deployed service boundaries.",
            )
        )
    manifests = dependencies.get("manifests", [])
    for tech in architecture.get("technology_stack", [])[:24]:
        evidence = tech.get("evidence", [])[:5]
        refs = [
            reference(by_path[item["path"]]).model_copy(update={"line": item.get("line")})
            for item in evidence
            if item.get("path") in by_path
        ]
        declarations = [
            {
                "name": dep["name"],
                "constraint": redact(str(dep.get("spec") or "unspecified")),
                "path": redact(manifest["manifest"]),
                "line": dep.get("line"),
            }
            for manifest in manifests
            for dep in manifest.get("dependencies", [])
            if any(item.get("path") == manifest["manifest"] for item in evidence)
            and str(dep.get("name", "")).lower().replace("-", "") == str(tech["name"]).lower().replace("-", "")
        ][:5]
        topics.append(
            Topic(
                id=f"technology:{tech['name']}",
                title=redact(tech["name"]),
                category="technology",
                basis="declared/imported",
                description=f"Detected as {redact(tech['role'])}; inspect its declaration or import evidence.",
                evidence=refs,
                details={"category": tech["role"], "observations": evidence, "declarations": declarations},
                limitations="Declarations/imports do not prove live configuration or developer motives.",
            )
        )
    for file in file_rows[:30]:
        node = by_path.get(file.path)
        reason = "declared entry point" if file.path in entry_paths else f"{file.category} inventory entry"
        topics.append(
            Topic(
                id=f"file:{node.node_id if node else file.id}",
                title=redact(file.path),
                category="structure",
                basis="source inventory",
                description=f"Prioritized as a {reason}. Language: {file.language}. Content: {file.content_status}.",
                evidence=[reference(node)] if node and file.content_status == "stored" else [],
                details={"language": file.language, "category": file.category, "reason": reason},
                limitations="Inventory presence does not prove behavior; source may be excluded or unsupported.",
            )
        )
    topics.extend(_feature(node, edge_pool, nodes) for node in candidates)
    node_count = db.scalar(select(func.count()).select_from(GraphNode).where(GraphNode.analysis_id == analysis.id)) or 0
    edge_count = db.scalar(select(func.count()).select_from(GraphEdge).where(GraphEdge.analysis_id == analysis.id)) or 0
    raw_coverage = architecture.get("coverage", {})
    if snapshot.source_type in {"website", "api"}:
        topics[0] = topics[0].model_copy(
            update={
                "description": (
                    "This version contains public markup or an API contract. "
                    "Private backend implementation and runtime workflows are unavailable."
                ),
                "limitations": "A public page or API specification is not evidence of private server implementation.",
            }
        )
    coverage = {
        key: raw_coverage.get(key)
        for key in ("by_language", "by_support", "by_parser", "symbols_extracted", "calls_observed", "note")
    }
    coverage.update(
        {
            "diagnostics": raw_coverage.get("diagnostics", [])[:20],
            "diagnostics_excerpt": len(raw_coverage.get("diagnostics", [])) > 20,
            "api_specifications_shown": len(raw_coverage.get("api_specifications", [])),
            "public_observations_shown": len(raw_coverage.get("public_observations", [])),
        }
    )
    return Understanding(
        version_id=analysis.snapshot_id,
        analysis_id=analysis.id,
        analyzer_version=analysis.analyzer_version,
        analysis_current=analysis.analyzer_version == ANALYZER_VERSION,
        source_type=snapshot.source_type,
        source_scope=(
            "Repository source; static analysis, not observed execution."
            if snapshot.source_type in {"github", "archive"}
            else "Public markup or API contract only; private backend implementation is unavailable."
        ),
        objective=redact(project.description) if project.description else None,
        topics=topics,
        counts={
            "graph_nodes": node_count,
            "graph_edges": edge_count,
            "files": architecture.get("overview", {}).get("files", 0),
            "feature_candidates_shown": len(candidates),
        },
        coverage=coverage,
        unknowns=[
            "Static relationships are not observed execution traces.",
            "Personal technology-selection reasons and contributions are unknown.",
            "Missing/unsupported/dynamic source cannot be filled in by AI.",
            "This is a prioritized excerpt; use source inventory and entity search for other declarations.",
        ],
        excerpt=True,
    )


def selected_topic(view: Understanding, topic_id: str) -> Topic:
    topic = next((item for item in view.topics if item.id == topic_id), None)
    if topic is None:
        raise NotFoundError("Topic not found in the selected source analysis.")
    return topic


def retrieve_topic(
    db: Session, project: Project, analysis: ProjectAnalysis, topic: Topic, question: str = ""
) -> list[SourceEvidence]:
    refs = [*topic.evidence, *(ref for step in topic.steps for ref in step.evidence)]
    evidence: list[SourceEvidence] = []
    for ref in refs:
        try:
            resolved = source_evidence(db, project, analysis, ref.symbol_id, ref.line)
        except (NotFoundError, SourceUnavailable):
            continue
        if any(
            record.file_id == resolved.file_id
            and record.start_line <= resolved.end_line
            and resolved.start_line <= record.end_line
            for record in evidence
        ):
            continue
        evidence.append(resolved)
        if len(evidence) == 1 and topic.category == "feature":
            symbol = db.get(GraphNode, (analysis.id, ref.symbol_id))
            # Preserve nearby branches of the selected declaration before unrelated neighbors.
            # This remains a bounded excerpt, not a claim to contain the whole function.
            if symbol is not None and symbol.kind in {"function", "endpoint"}:
                while len(evidence) < 3 and resolved.end_line < (symbol.line_end or resolved.end_line):
                    try:
                        continuation = source_evidence(db, project, analysis, ref.symbol_id, resolved.end_line + 1)
                    except (NotFoundError, SourceUnavailable):
                        break
                    evidence.append(continuation)
                    resolved = continuation
        if len(evidence) == 5:
            break
    if evidence and question and topic.category == "overview" and len(evidence) < 5:
        from .explanation import matching_section

        section = matching_section(db, project, analysis, evidence[0], question)
        if section is not None:
            evidence.insert(0, section)
    if evidence and question and topic.category == "feature" and len(evidence) < 5:
        from .explanation import retrieve

        for record in retrieve(db, project, analysis, evidence[0].symbol_id, question):
            if not any(
                existing.file_id == record.file_id
                and existing.start_line <= record.end_line
                and record.start_line <= existing.end_line
                for existing in evidence
            ):
                evidence.append(record)
            if len(evidence) == 5:
                break
    return evidence
