"""Deterministic architecture scopes over the existing source inventory and graph."""

import hashlib
import posixpath
from collections.abc import Iterator

from sqlalchemy import case, func, literal, select
from sqlalchemy.orm import Session, aliased

from src.platform.services.errors import NotFoundError

from .models import GraphEdge, GraphNode, ProjectAnalysis, SnapshotFile

DEFAULT_CATEGORIES = ("source", "database", "dependencies", "configuration", "build", "infrastructure")


def normalized_prefix(value: str) -> str:
    if "\\" in value or "\x00" in value or value.startswith("/") or ".." in value.split("/"):
        raise ValueError("Select an existing relative source directory.")
    path = posixpath.normpath(value)
    return "" if path == "." else path.rstrip("/") + "/"


def _group(db, column, prefix):
    relative = func.substr(column, len(prefix) + 1)
    slash = func.strpos(relative, "/") if db.get_bind().dialect.name == "postgresql" else func.instr(relative, "/")
    return case((slash > 0, literal("dir:") + func.substr(relative, 1, slash - 1)), else_=literal("files:"))


def _filters(file, snapshot, prefix, categories, include_examples):
    filters = [file.snapshot_id == snapshot]
    if prefix:
        filters.append(file.path.startswith(prefix, autoescape=True))
    if categories:
        filters.append(file.category.in_(categories))
    if not include_examples:
        filters.extend(
            [
                ~file.path.startswith("examples/"),
                ~file.path.contains("/examples/"),
                ~file.path.startswith("example/"),
                ~file.path.contains("/example/"),
            ]
        )
    return filters


def hierarchy(
    db: Session,
    analysis: ProjectAnalysis,
    *,
    prefix: str = "",
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    include_examples: bool = False,
    limit: int = 100,
    edge_limit: int = 300,
) -> dict:
    """Aggregate in SQL; never serialize the full stored graph for an overview."""
    prefix = normalized_prefix(prefix)
    group = _group(db, SnapshotFile.path, prefix)
    grouped = (
        select(
            group.label("key"),
            func.count().label("files"),
            func.sum(SnapshotFile.size_bytes).label("bytes"),
        )
        .where(*_filters(SnapshotFile, analysis.snapshot_id, prefix, categories, include_examples))
        .group_by(group)
        .subquery()
    )
    group_total = db.scalar(select(func.count()).select_from(grouped)) or 0
    file_total = db.scalar(select(func.sum(grouped.c.files))) or 0
    rows = db.execute(select(grouped).order_by(grouped.c.files.desc(), grouped.c.key).limit(limit)).mappings()
    groups = []
    for row in rows:
        key = row["key"]
        directory = key.startswith("dir:")
        scope = prefix + key[4:] + "/" if directory else prefix
        groups.append(
            {
                "id": "group:" + hashlib.sha256(f"{analysis.id}\0{prefix}\0{key}".encode()).hexdigest()[:24],
                "key": key,
                "name": key[4:] if directory else "Files in this directory",
                "kind": "directory_group" if directory else "file_group",
                "prefix": scope,
                "files": row["files"],
                "bytes": row["bytes"],
                "basis": "Deterministic grouping of actual immutable inventory paths; not a running service.",
            }
        )
    kind_rows = db.execute(
        select(group, GraphNode.kind, func.count())
        .select_from(GraphNode)
        .join(SnapshotFile, SnapshotFile.path == GraphNode.path)
        .where(
            GraphNode.analysis_id == analysis.id,
            *_filters(SnapshotFile, analysis.snapshot_id, prefix, categories, include_examples),
        )
        .group_by(group, GraphNode.kind)
    )
    kinds: dict[str, dict[str, int]] = {}
    for key, kind, count in kind_rows:
        kinds.setdefault(key, {})[kind] = count
    for item in groups:
        item["entity_kinds"] = kinds.get(item["key"], {})
    source, target = aliased(GraphNode), aliased(GraphNode)
    source_file, target_file = aliased(SnapshotFile), aliased(SnapshotFile)
    source_group, target_group = _group(db, source.path, prefix), _group(db, target.path, prefix)
    aggregate = (
        select(
            source_group.label("source"),
            target_group.label("target"),
            GraphEdge.kind.label("kind"),
            func.count().label("count"),
        )
        .select_from(GraphEdge)
        .join(source, (source.analysis_id == GraphEdge.analysis_id) & (source.node_id == GraphEdge.source_id))
        .join(target, (target.analysis_id == GraphEdge.analysis_id) & (target.node_id == GraphEdge.target_id))
        .join(source_file, source_file.path == source.path)
        .join(target_file, target_file.path == target.path)
        .where(
            GraphEdge.analysis_id == analysis.id,
            GraphEdge.kind != "CONTAINS",
            *_filters(source_file, analysis.snapshot_id, prefix, categories, include_examples),
            *_filters(target_file, analysis.snapshot_id, prefix, categories, include_examples),
        )
        .group_by(source_group, target_group, GraphEdge.kind)
        .subquery()
    )
    aggregate_total = db.scalar(select(func.count()).select_from(aggregate)) or 0
    keys = {item["key"] for item in groups}
    aggregates = [
        dict(row)
        for row in db.execute(
            select(aggregate)
            .where(aggregate.c.source.in_(keys), aggregate.c.target.in_(keys))
            .order_by(aggregate.c.count.desc(), aggregate.c.source, aggregate.c.target, aggregate.c.kind)
            .limit(edge_limit)
        ).mappings()
    ]
    stored_nodes = db.scalar(select(func.count()).select_from(GraphNode).where(GraphNode.analysis_id == analysis.id))
    stored_edges = db.scalar(select(func.count()).select_from(GraphEdge).where(GraphEdge.analysis_id == analysis.id))
    return {
        "version_id": analysis.snapshot_id,
        "analysis_id": analysis.id,
        "prefix": prefix,
        "parent": prefix.rstrip("/").rsplit("/", 1)[0] + "/" if "/" in prefix.rstrip("/") else "",
        "groups": groups,
        "relationships": aggregates,
        "scope_files": file_total,
        "loaded_files": sum(item["files"] for item in groups),
        "total_groups": group_total,
        "loaded_groups": len(groups),
        "total_aggregates": aggregate_total,
        "loaded_aggregates": len(aggregates),
        "omitted_aggregates": aggregate_total - len(aggregates),
        "stored_nodes": stored_nodes,
        "stored_edges": stored_edges,
        "categories": list(categories),
        "include_examples": include_examples,
        "limits": {"groups": limit, "aggregates": edge_limit},
        "truncated": len(groups) < group_total or len(aggregates) < aggregate_total,
        "semantics": (
            "Aggregates count stored directed relationships, not invented direct connections or runtime traffic."
        ),
    }


def aggregate_members(
    db: Session,
    analysis: ProjectAnalysis,
    *,
    prefix: str,
    source_key: str,
    target_key: str,
    kind: str,
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    include_examples: bool = False,
    offset: int = 0,
    limit: int = 50,
) -> dict:
    """Inspect real backing edges using the same scope/grouping as the summary."""
    from .graph import edge_view

    prefix = normalized_prefix(prefix)
    source, target = aliased(GraphNode), aliased(GraphNode)
    source_file, target_file = aliased(SnapshotFile), aliased(SnapshotFile)
    query = (
        select(GraphEdge)
        .join(source, (source.analysis_id == GraphEdge.analysis_id) & (source.node_id == GraphEdge.source_id))
        .join(target, (target.analysis_id == GraphEdge.analysis_id) & (target.node_id == GraphEdge.target_id))
        .join(source_file, source_file.path == source.path)
        .join(target_file, target_file.path == target.path)
        .where(
            GraphEdge.analysis_id == analysis.id,
            GraphEdge.kind == kind,
            _group(db, source.path, prefix) == source_key,
            _group(db, target.path, prefix) == target_key,
            *_filters(source_file, analysis.snapshot_id, prefix, categories, include_examples),
            *_filters(target_file, analysis.snapshot_id, prefix, categories, include_examples),
        )
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    if not total:
        raise NotFoundError("No matching stored relationships in this source scope.")
    edges = db.scalars(query.order_by(GraphEdge.edge_id).limit(limit).offset(offset))
    return {"items": [edge_view(edge) for edge in edges], "total": total, "limit": limit, "offset": offset}


def entities(
    db: Session,
    analysis: ProjectAnalysis,
    *,
    prefix: str = "",
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    include_examples: bool = False,
    kinds: tuple[str, ...] = ("file",),
    direct_files: bool = False,
    search: str = "",
    limit: int = 120,
    offset: int = 0,
) -> dict:
    from .graph import edge_view, node_view

    prefix = normalized_prefix(prefix)
    inventory = select(SnapshotFile.path).where(
        *_filters(SnapshotFile, analysis.snapshot_id, prefix, categories, include_examples)
    )
    declared_dependencies = select(GraphEdge.target_id).where(
        GraphEdge.analysis_id == analysis.id,
        GraphEdge.kind == "DEPENDS_ON",
        GraphEdge.source_id.in_(
            select(GraphNode.node_id).where(GraphNode.analysis_id == analysis.id, GraphNode.path.in_(inventory))
        ),
    )
    query = select(GraphNode).where(
        GraphNode.analysis_id == analysis.id,
        GraphNode.path.in_(inventory)
        | ((GraphNode.kind == "dependency") & GraphNode.node_id.in_(declared_dependencies)),
    )
    if kinds:
        query = query.where(GraphNode.kind.in_(kinds))
    if direct_files:
        query = query.where(_group(db, GraphNode.path, prefix) == "files:")
    if search:
        query = query.where(
            func.lower(GraphNode.name).contains(search.lower(), autoescape=True)
            | func.lower(GraphNode.path).contains(search.lower(), autoescape=True)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    priority = case(
        (GraphNode.kind == "endpoint", 0),
        (GraphNode.kind == "class", 1),
        (GraphNode.kind == "function", 2),
        (GraphNode.kind == "file", 3),
        else_=4,
    )
    nodes = list(db.scalars(query.order_by(priority, GraphNode.path, GraphNode.node_id).limit(limit).offset(offset)))
    ids = [node.node_id for node in nodes]
    edge_query = select(GraphEdge).where(
        GraphEdge.analysis_id == analysis.id, GraphEdge.source_id.in_(ids), GraphEdge.target_id.in_(ids)
    )
    edge_total = db.scalar(select(func.count()).select_from(edge_query.subquery())) or 0
    edges = list(db.scalars(edge_query.order_by(GraphEdge.kind, GraphEdge.edge_id).limit(400)))
    return {
        "version_id": analysis.snapshot_id,
        "analysis_id": analysis.id,
        "nodes": [node_view(node) for node in nodes],
        "edges": [edge_view(edge) for edge in edges],
        "total_nodes": total,
        "loaded_nodes": len(nodes),
        "total_scope_edges": edge_total,
        "loaded_edges": len(edges),
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(nodes) < total,
        "truncated": total > len(nodes) or edge_total > len(edges),
        "prefix": prefix,
        "edge_scope": "Relationships between the current node page; not the entire matching graph.",
    }


def cycle_witnesses(nodes: list[dict], edges: list[dict], limit: int = 10) -> list[dict]:
    """Directed DFS back-edge witnesses in the returned graph, never exhaustive cycles."""
    adjacency: dict[str, list[dict]] = {node["id"]: [] for node in nodes}
    for edge in sorted(edges, key=lambda item: item["id"]):
        if edge["source"] in adjacency and edge["target"] in adjacency:
            adjacency[edge["source"]].append(edge)
    state: dict[str, int] = {}
    witnesses: list[dict] = []
    for root in sorted(adjacency):
        if state.get(root):
            continue
        state[root] = 1
        stack: list[tuple[str, Iterator[dict]]] = [(root, iter(adjacency[root]))]
        trail: list[dict] = []
        while stack:
            current, iterator = stack[-1]
            next_edge = next(iterator, None)
            if next_edge is None:
                state[current] = 2
                stack.pop()
                if trail:
                    trail.pop()
                continue
            edge = next_edge
            target = edge["target"]
            if state.get(target) == 1:
                index = next(i for i, (node, _) in enumerate(stack) if node == target)
                cycle = trail[index:] + [edge]
                witnesses.append({"nodes": [item["source"] for item in cycle] + [target], "edges": cycle})
                if len(witnesses) >= limit:
                    return witnesses
            elif not state.get(target):
                state[target] = 1
                trail.append(edge)
                stack.append((target, iter(adjacency[target])))
    return witnesses
