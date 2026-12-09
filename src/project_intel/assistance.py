"""Bounded read-only evidence lookup for project questions."""

from sqlalchemy.orm import Session

from src.platform.models import Project
from src.platform.services.errors import NotFoundError

from . import graph
from .models import ProjectAnalysis
from .source import SourceUnavailable, excerpt


def search_evidence(db: Session, project: Project, analysis_id: str, query: str) -> dict:
    analysis = db.get(ProjectAnalysis, analysis_id)
    if analysis is None or analysis.project_id != project.id or analysis.status != "ready":
        raise NotFoundError("Completed analysis not found in this project.")
    nodes, total = graph.query_nodes(
        db,
        analysis.id,
        kinds=["file", "module", "class", "function", "endpoint"],
        search=query,
        limit=10,
        offset=0,
    )
    sources: list[dict] = []
    seen = set()
    for node in nodes:
        path = node.get("path")
        if not path or path in seen or len(sources) >= 3:
            continue
        seen.add(path)
        try:
            source = excerpt(db, project, analysis.snapshot_id, path, node.get("line_start") or 1)
        except SourceUnavailable:
            continue
        source["lines"] = [line[:250] for line in source["lines"][:30]]
        sources.append(source)
    return {"query": query, "total": total, "nodes": nodes, "sources": sources}
