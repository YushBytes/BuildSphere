"""Artifact API: list, metadata, verified content. Project-scoped; other tenants get 403, foreign ids 404."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project
from src.platform.services.errors import NotFoundError

from . import service
from .models import Artifact

router = APIRouter(
    prefix="/v1/projects/{project_id}/artifacts", dependencies=[Depends(require_api_key)], tags=["artifacts"]
)


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    project_id: str
    run_id: str | None
    task_id: str | None
    artifact_type: str
    name: str
    version: int
    media_type: str
    size_bytes: int
    sha256: str
    metadata: dict = Field(validation_alias="metadata_json")
    created_at: datetime


class ArtifactPage(BaseModel):
    items: list[ArtifactRead]
    total: int
    limit: int
    offset: int


def _artifact(db: Session, project: Project, artifact_id: str) -> Artifact:
    artifact = service.get_for_project(db, project.id, artifact_id)
    if artifact is None:
        raise NotFoundError(f"Artifact {artifact_id} not found.")
    return artifact


@router.get("", response_model=ArtifactPage)
def list_artifacts(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    run_id: str | None = Query(None, max_length=36),
    artifact_type: str | None = Query(None, max_length=60),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    rows, total = service.list_for_project(
        db, project.id, run_id=run_id, artifact_type=artifact_type, limit=limit, offset=offset
    )
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/{artifact_id}", response_model=ArtifactRead)
def get_artifact(artifact_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _artifact(db, project, artifact_id)


@router.get("/{artifact_id}/content")
def get_artifact_content(
    artifact_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    artifact = _artifact(db, project, artifact_id)
    if artifact.artifact_type == "repository_archive":
        return JSONResponse(
            status_code=409,
            content={
                "code": "source_archive_restricted",
                "detail": "Raw source archives are internal acquisition inputs. Use authorized source browsing.",
            },
            headers={"Cache-Control": "private, no-store"},
        )
    try:
        content = service.read(db, artifact)
    except service.ArtifactIntegrityError:
        return JSONResponse(
            status_code=409,
            content={"code": "artifact_integrity_failed", "detail": "Stored content failed integrity verification."},
        )
    return Response(
        content=content.data,
        media_type=artifact.media_type,
        headers={
            "ETag": f'"{artifact.sha256}"',
            "X-Content-SHA256": artifact.sha256,
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="artifact-{artifact.id}"',
        },
    )
