"""Authorized, version-explicit Code Explorer services over shared source storage."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project
from src.project_intel import explorer
from src.project_intel.foundation import scoped_analysis
from src.project_intel.source import SourceUnavailable

router = APIRouter(
    prefix="/v1/projects/{project_id}/repository/snapshots/{version_id}/analyses/{analysis_id}/code",
    tags=["code-explorer"],
    dependencies=[Depends(require_api_key)],
)


def context(
    version_id: str,
    analysis_id: str,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    return db, project, scoped_analysis(db, project, version_id, analysis_id)


@router.get("/directory")
def directory(
    prefix: str = Query("", max_length=500),
    focus: str = Query("", max_length=500),
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000000),
    ctx=Depends(context),
):
    db, _, analysis = ctx
    try:
        return {
            **explorer.directory(db, analysis, prefix, limit, offset, focus),
            "version_id": analysis.snapshot_id,
            "analysis_id": analysis.id,
        }
    except ValueError:
        raise HTTPException(422, "Select a valid relative source directory.") from None


@router.get("/source")
def source(
    path: str = Query(min_length=1, max_length=500),
    start: int = Query(1, ge=1, le=1000000),
    count: int = Query(160, ge=1, le=200),
    ctx=Depends(context),
):
    db, project, analysis = ctx
    try:
        return {
            **explorer.source_range(db, project, analysis, path, start, count),
            "version_id": analysis.snapshot_id,
            "analysis_id": analysis.id,
        }
    except SourceUnavailable as error:
        raise HTTPException(error.status, {"code": error.code, "detail": error.detail}) from None


@router.get("/outline")
def outline(
    path: str = Query(min_length=1, max_length=500),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1000000),
    ctx=Depends(context),
):
    db, project, analysis = ctx
    try:
        explorer.read_source(db, project, analysis.snapshot_id, path)
    except SourceUnavailable as error:
        raise HTTPException(error.status, {"code": error.code, "detail": error.detail}) from None
    return {
        **explorer.outline(db, analysis, path, limit, offset),
        "version_id": analysis.snapshot_id,
        "analysis_id": analysis.id,
    }


@router.get("/search")
def search(
    query: str = Query(min_length=1, max_length=160),
    mode: Literal["path", "symbol", "literal", "discovery"] = "path",
    prefix: str = Query("", max_length=500),
    category: str = Query("", max_length=30),
    language: str = Query("", max_length=30),
    case_sensitive: bool = False,
    cursor: int = Query(0, ge=0, le=1000000000000),
    limit: int = Query(40, ge=1, le=100),
    ctx=Depends(context),
):
    db, project, analysis = ctx
    try:
        return {
            **explorer.search(
                db,
                project,
                analysis,
                query=query,
                mode=mode,
                prefix=prefix,
                category=category,
                language=language,
                case_sensitive=case_sensitive,
                cursor=cursor,
                limit=limit,
            ),
            "version_id": analysis.snapshot_id,
            "analysis_id": analysis.id,
        }
    except ValueError:
        raise HTTPException(422, "Select a valid relative search directory.") from None
