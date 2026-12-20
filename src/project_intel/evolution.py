"""Database-paged differences of stable extracted relationship identities."""

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session, aliased

from .models import GraphEdge, GraphNode, ProjectAnalysis


def functionality_changes(db: Session, before: ProjectAnalysis, after: ProjectAnalysis, limit: int) -> dict:
    def nodes(analysis: ProjectAnalysis):
        return (
            select(GraphNode.node_id, GraphNode.kind, GraphNode.name, GraphNode.path)
            .where(GraphNode.analysis_id == analysis.id, GraphNode.kind.in_(["endpoint", "table", "component"]))
            .subquery()
        )

    old, new = nodes(before), nodes(after)
    changes = union_all(
        select(new, literal("added").label("change"))
        .select_from(new.outerjoin(old, new.c.node_id == old.c.node_id))
        .where(old.c.node_id.is_(None)),
        select(old, literal("removed").label("change"))
        .select_from(old.outerjoin(new, old.c.node_id == new.c.node_id))
        .where(new.c.node_id.is_(None)),
    ).subquery()
    total = db.scalar(select(func.count()).select_from(changes)) or 0
    rows = db.execute(select(changes).order_by(changes.c.kind, changes.c.name, changes.c.node_id).limit(limit))
    return {
        "items": [dict(row) for row in rows.mappings()],
        "total": total,
        "truncated": total > limit,
        "qualification": "Extracted endpoints, tables and components. Runtime behavior needs separate verification.",
    }


def import_impact(db: Session, analysis: ProjectAnalysis, changed_paths: list[str], limit: int = 100) -> dict:
    """Find direct importers of the changed paths in this version's verified graph."""
    source, target = aliased(GraphNode), aliased(GraphNode)
    rows = (
        db.execute(
            select(source.path.label("importer"), target.path.label("dependency"), GraphEdge.edge_id)
            .select_from(GraphEdge)
            .join(source, (source.analysis_id == GraphEdge.analysis_id) & (source.node_id == GraphEdge.source_id))
            .join(target, (target.analysis_id == GraphEdge.analysis_id) & (target.node_id == GraphEdge.target_id))
            .where(GraphEdge.analysis_id == analysis.id, GraphEdge.kind == "IMPORTS", target.path.in_(changed_paths))
            .order_by(target.path, source.path, GraphEdge.edge_id)
            .limit(limit + 1)
        )
        .mappings()
        .all()
    )
    return {
        "analysis_id": analysis.id,
        "items": [dict(row) for row in rows[:limit]],
        "truncated": len(rows) > limit,
    }


def relationship_changes(db: Session, before: ProjectAnalysis, after: ProjectAnalysis, limit: int, offset: int) -> dict:
    # IDs derive from extracted endpoint keys, never analysis IDs. Some endpoint keys
    # include source locations, so moving those endpoints can appear as remove/add.
    # Compare identical analyzer versions only; callers enforce that precondition.
    old = select(GraphEdge).where(GraphEdge.analysis_id == before.id, GraphEdge.kind != "CONTAINS").subquery()
    new = select(GraphEdge).where(GraphEdge.analysis_id == after.id, GraphEdge.kind != "CONTAINS").subquery()
    columns = ("edge_id", "kind", "source_id", "target_id")
    added = (
        select(*(new.c[key] for key in columns), literal("added").label("change"))
        .select_from(new.outerjoin(old, new.c.edge_id == old.c.edge_id))
        .where(old.c.edge_id.is_(None))
    )
    removed = (
        select(*(old.c[key] for key in columns), literal("removed").label("change"))
        .select_from(old.outerjoin(new, old.c.edge_id == new.c.edge_id))
        .where(new.c.edge_id.is_(None))
    )
    changes = union_all(added, removed).subquery()
    counts = dict(
        (kind, count) for kind, count in db.execute(select(changes.c.change, func.count()).group_by(changes.c.change))
    )
    rows = (
        db.execute(
            select(changes).order_by(changes.c.change, changes.c.kind, changes.c.edge_id).limit(limit).offset(offset)
        )
        .mappings()
        .all()
    )
    node_ids = {row[key] for row in rows for key in ("source_id", "target_id")}
    nodes = (
        {
            (row.analysis_id, row.node_id): row
            for row in db.scalars(
                select(GraphNode).where(
                    GraphNode.analysis_id.in_([before.id, after.id]), GraphNode.node_id.in_(node_ids)
                )
            ).all()
        }
        if node_ids
        else {}
    )
    items = []
    for row in rows:
        analysis_id = after.id if row["change"] == "added" else before.id
        source, target = nodes.get((analysis_id, row["source_id"])), nodes.get((analysis_id, row["target_id"]))
        items.append(
            {
                **dict(row),
                "analysis_id": analysis_id,
                "source_name": source.name if source else row["source_id"],
                "source_path": source.path if source else None,
                "target_name": target.name if target else row["target_id"],
                "target_path": target.path if target else None,
            }
        )
    return {
        "items": items,
        "counts": counts,
        "total": sum(counts.values()),
        "limit": limit,
        "offset": offset,
        "baseline_analysis_id": before.id,
        "candidate_analysis_id": after.id,
        "analyzer_version": before.analyzer_version,
        "note": (
            "Static extracted relationships, excluding containment. A changed relationship appears as removal "
            "and addition. Moving location-keyed endpoints can also appear as remove/add. "
            "This is not an observed runtime trace."
        ),
    }
