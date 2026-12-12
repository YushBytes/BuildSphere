"""Version-explicit X-Ray projections; no separate graph persistence or AI service."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.config import get_settings
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project
from src.project_intel import graph, xray
from src.project_intel.foundation import scoped_analysis

router = APIRouter(
    prefix="/v1/projects/{project_id}/repository/snapshots/{version_id}/analyses/{analysis_id}/xray",
    tags=["project-xray"],
    dependencies=[Depends(require_api_key)],
)
CATEGORIES = {
    "source",
    "database",
    "dependencies",
    "configuration",
    "build",
    "infrastructure",
    "documentation",
    "test",
    "unknown",
    "static_asset",
    "generated",
}


def categories(value):
    if value == "all":
        return ()
    result = tuple(part.strip() for part in value.split(","))
    if not result or any(part not in CATEGORIES for part in result):
        raise HTTPException(422, "Select supported inventory categories or all.")
    return result


@router.get("/hierarchy")
def hierarchy(
    version_id: str,
    analysis_id: str,
    response: Response,
    prefix: str = Query("", max_length=500),
    category: str = Query(",".join(xray.DEFAULT_CATEGORIES), min_length=1, max_length=200),
    include_examples: bool = False,
    limit: int = Query(100, ge=1, le=100),
    edge_limit: int = Query(300, ge=1, le=300),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    analysis = scoped_analysis(db, project, version_id, analysis_id)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return xray.hierarchy(
            db,
            analysis,
            prefix=prefix,
            categories=categories(category),
            include_examples=include_examples,
            limit=limit,
            edge_limit=edge_limit,
        )
    except ValueError:
        raise HTTPException(422, "Select a valid relative source directory.") from None


@router.get("/aggregate-members")
def aggregate_members(
    version_id: str,
    analysis_id: str,
    response: Response,
    source_key: str = Query(min_length=1, max_length=505),
    target_key: str = Query(min_length=1, max_length=505),
    kind: str = Query(min_length=1, max_length=30),
    prefix: str = Query("", max_length=500),
    category: str = Query(",".join(xray.DEFAULT_CATEGORIES), min_length=1, max_length=200),
    include_examples: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    analysis = scoped_analysis(db, project, version_id, analysis_id)
    if kind not in graph.EDGE_KINDS or kind == "CONTAINS":
        raise HTTPException(422, "Select an aggregated stored relationship kind.")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        result = xray.aggregate_members(
            db,
            analysis,
            prefix=prefix,
            source_key=source_key,
            target_key=target_key,
            kind=kind,
            categories=categories(category),
            include_examples=include_examples,
            limit=limit,
            offset=offset,
        )
    except ValueError:
        raise HTTPException(422, "Select a valid relative source directory.") from None
    return {**result, "version_id": version_id, "analysis_id": analysis_id}


@router.get("/entities")
def entities(
    version_id: str,
    analysis_id: str,
    response: Response,
    prefix: str = Query("", max_length=500),
    category: str = Query(",".join(xray.DEFAULT_CATEGORIES), min_length=1, max_length=200),
    include_examples: bool = False,
    kinds: str = Query("file", min_length=1, max_length=200),
    direct_files: bool = False,
    search: str = Query("", max_length=200),
    limit: int = Query(120, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1000000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    analysis = scoped_analysis(db, project, version_id, analysis_id)
    selected_kinds = tuple(part.strip() for part in kinds.split(","))
    if any(kind not in graph.NODE_KINDS for kind in selected_kinds):
        raise HTTPException(422, "Select supported stored entity kinds.")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return xray.entities(
            db,
            analysis,
            prefix=prefix,
            categories=categories(category),
            include_examples=include_examples,
            kinds=selected_kinds,
            direct_files=direct_files,
            search=search,
            limit=limit,
            offset=offset,
        )
    except ValueError:
        raise HTTPException(422, "Select a valid relative source directory.") from None


@router.get("/neighborhood")
def neighborhood(
    version_id: str,
    analysis_id: str,
    response: Response,
    node: str = Query(min_length=1, max_length=40),
    depth: int = Query(1, ge=1),
    direction: str = Query("both", pattern="^(in|out|both)$"),
    kinds: str = Query("CALLS,IMPORTS,DEPENDS_ON,EXPOSES,IMPLEMENTS,READS_FROM,WRITES_TO,REFERENCES", max_length=300),
    max_nodes: int = Query(200, ge=1, le=2000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    analysis = scoped_analysis(db, project, version_id, analysis_id)
    selected_kinds = [part.strip() for part in kinds.split(",") if part.strip()]
    if not selected_kinds or any(kind not in graph.EDGE_KINDS for kind in selected_kinds):
        raise HTTPException(422, "Select supported stored relationship kinds.")
    if depth > min(6, get_settings().pi_max_traversal_depth):
        raise HTTPException(422, "Requested depth exceeds the bounded X-Ray traversal limit.")
    result = graph.traverse(
        db, analysis.id, node, depth=depth, edge_kinds=selected_kinds, direction=direction, max_nodes=max_nodes
    )
    if result is None:
        raise HTTPException(404, "Entity not found in the selected source analysis.")
    response.headers["Cache-Control"] = "private, no-store"
    return {
        **result,
        "version_id": version_id,
        "analysis_id": analysis_id,
        "cycle_witnesses": xray.cycle_witnesses(result["nodes"], result["edges"]),
        "cycle_scope": "At most ten directed witnesses in the bounded returned graph; not exhaustive.",
        "semantics": (
            "Bounded static reachability; incoming results are potential review candidates, not guaranteed effects."
        ),
    }
