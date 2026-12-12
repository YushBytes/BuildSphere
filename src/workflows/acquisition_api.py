"""Unified acquisition previews and bounded completion views over existing repository workflows."""

import hashlib
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.acquisition.network import AcquisitionError, normalize_url
from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine.api import get_registry
from src.boom.engine.service import RunConflict
from src.config import get_settings
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.models import Project, User
from src.platform.secrets.service import SecretError
from src.platform.services.auth import get_current_user
from src.project_intel.analyzers import ANALYZER_VERSION, analyze_file
from src.project_intel.api_documents import MAX_DOCUMENT_BYTES, parse_document
from src.project_intel.foundation import scoped_version
from src.project_intel.github import GitHubError, parse_repository_url, validate_ref
from src.project_intel.models import ProjectAnalysis, RepositorySnapshot
from src.project_intel.service import static_payload_limit

from .acquisition import github_client, package_document
from .project_intel_api import _analysis_view, _artifact_json, _error, _run_view, _snapshot_view, _start, _upload_retry

router = APIRouter(
    prefix="/v1/projects/{project_id}/repository", tags=["project-acquisition"], dependencies=[Depends(require_api_key)]
)
_PREVIEWS = BoundedSemaphore(4)
_KEY = Header(default=None, alias="Idempotency-Key", max_length=255)


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["github", "website"]
    url: str = Field(min_length=8, max_length=300)
    ref: str | None = Field(default=None, max_length=200)
    credential_ref: str | None = Field(default=None, pattern=r"^secret:[0-9a-f-]{36}$")


@router.get("/acquisition/capabilities")
def capabilities(project: Project = Depends(get_authorized_project)):
    settings = get_settings()
    return {
        "analyzer_version": ANALYZER_VERSION,
        "source_types": ["github", "archive", "selected_folder", "website", "api_specification"],
        "limits": {
            "archive_bytes": settings.pi_max_archive_bytes,
            "file_bytes": settings.pi_max_file_bytes,
            "files": settings.pi_max_files,
            "uncompressed_bytes": settings.pi_max_uncompressed_bytes,
            "snapshot_bytes": settings.pi_max_snapshot_bytes,
            "api_document_bytes": min(MAX_DOCUMENT_BYTES, settings.pi_max_file_bytes),
            "public_metadata_bytes": min(MAX_DOCUMENT_BYTES, settings.pi_max_file_bytes),
            "static_payload_bytes": static_payload_limit(),
        },
        "private_repository_access": (
            "project-scoped managed repository secret; external credential verification outstanding"
        ),
        "languages": {
            "python": "standard-library AST; supported constructs",
            "javascript": "Tree-sitter JS/JSX; conservative resolution",
            "typescript": "Tree-sitter TS/TSX; conservative resolution",
            "sql": "heuristic DDL",
            "html": "static markup observations",
        },
        "other_languages": "Detected and inventoried; no unsupported deep-analysis claim",
        "public_metadata_policy": (
            "HTTPS443, public DNS pinned to connection, no redirects, query strings, cookies, scripts "
            "or external references"
        ),
        "execution": False,
        "model_required": False,
    }


@router.post("/acquisition/preview")
def preview(
    payload: PreviewInput,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if project.is_archived:
        return _error(409, "project_archived", "Restore the project before acquiring source.")
    if not _PREVIEWS.acquire(blocking=False):
        return _error(429, "preview_busy", "Source validation is busy. Try again shortly.")
    try:
        if payload.kind == "website":
            if payload.credential_ref or payload.ref:
                return _error(
                    422,
                    "invalid_source_options",
                    "Public metadata acquisition does not accept repository credentials or revisions.",
                )
            url = normalize_url(payload.url)
            return {
                "kind": "website",
                "url": url,
                "destination": project.name,
                "verified": False,
                "note": (
                    "Syntax validated only. DNS and public-network policy are enforced by the worker; "
                    "no source has been fetched."
                ),
                "scope": "Public client markup or API metadata; private server implementation unavailable.",
            }
        repo = parse_repository_url(payload.url)
        client = github_client(db, project, user, payload.credential_ref)
        metadata = client.repository(repo)
        revision = validate_ref(payload.ref) if payload.ref else metadata["default_branch"]
        if not revision:
            return _error(422, "repository_empty", "The repository has no source revision.")
        commit, _ = client.resolve_commit(repo, revision)
        matches = db.scalars(
            select(RepositorySnapshot)
            .where(
                RepositorySnapshot.project_id == project.id,
                RepositorySnapshot.repository_url == repo.url,
                RepositorySnapshot.commit_sha == commit,
            )
            .limit(5)
        ).all()
        return {
            "kind": "github",
            "url": repo.url,
            "destination": project.name,
            "verified": True,
            "repository": metadata,
            "ref": revision,
            "commit_sha": commit,
            "matching_versions": [item.id for item in matches],
            "note": (
                "Repository and revision verified; GitHub's reported size is metadata, not a verified archive "
                "download size. The worker resolves the immutable commit again."
            ),
        }
    except (GitHubError, AcquisitionError, SecretError) as exc:
        return _error(exc.status if isinstance(exc, SecretError) else 422, exc.code.lower(), exc.message)
    finally:
        _PREVIEWS.release()


@router.post("/imports/specification", status_code=202)
async def specification(
    request: Request,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = _KEY,
):
    if project.is_archived:
        return _error(409, "project_archived", "Restore the project before acquiring source.")
    raw = await request.body()
    if len(raw) > min(MAX_DOCUMENT_BYTES, get_settings().pi_max_file_bytes):
        return _error(413, "document_too_large", "The API specification exceeds the configured file/document limit.")
    try:
        text = raw.decode("utf-8")
        parse_document(text)
        filename = "openapi.json" if text.lstrip().startswith("{") else "openapi.yaml"
        parsed = analyze_file(filename, "json" if filename.endswith(".json") else "yaml", text)
        if parsed["error"]:
            raise ValueError(parsed["error"])
    except (ValueError, UnicodeError) as exc:
        return _error(
            422, "invalid_api_specification", str(exc) if isinstance(exc, ValueError) else "Use UTF-8 JSON or YAML."
        )
    data = package_document(filename, raw)
    if idempotency_key:
        try:
            repeated = _upload_retry(db, project, idempotency_key, "api", hashlib.sha256(data).hexdigest())
        except RunConflict as exc:
            return _error(409, "idempotency_conflict", str(exc))
        if repeated:
            response.status_code = 200
            return _run_view(db, repeated)
    row = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="repository_archive",
        name="api-specification.zip",
        data=data,
        media_type="application/zip",
        metadata={"format": "zip", "source_scope": "API specification only"},
        created_by=user.id,
    )
    db.commit()
    return _start(
        db,
        registry,
        project,
        user,
        {"source": "api", "archive_artifact_id": row.id, "archive_sha256": row.sha256},
        idempotency_key,
        response,
    )


class WebsiteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=300)


@router.post("/imports/website", status_code=202)
def website(
    payload: WebsiteInput,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = _KEY,
):
    if project.is_archived:
        return _error(409, "project_archived", "Restore the project before acquiring source.")
    try:
        url = normalize_url(payload.url)
    except AcquisitionError as exc:
        return _error(422, exc.code.lower(), exc.message)
    return _start(db, registry, project, user, {"source": "website", "url": url}, idempotency_key, response)


@router.post("/snapshots/{snapshot_id}/reanalyze", status_code=202)
def reanalyze(
    snapshot_id: str,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = _KEY,
):
    if project.is_archived:
        return _error(409, "project_archived", "Restore the project before analyzing source.")
    scoped_version(db, project, snapshot_id)
    return _start(
        db, registry, project, user, {"source": "snapshot", "snapshot_id": snapshot_id}, idempotency_key, response
    )


@router.get("/acquisition/summary/{analysis_id}")
def summary(analysis_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    analysis = db.get(ProjectAnalysis, analysis_id)
    if analysis is None or analysis.project_id != project.id or analysis.organization_id != project.organization_id:
        return _error(404, "analysis_not_found", "Analysis not found in this project.")
    snapshot = scoped_version(db, project, analysis.snapshot_id)
    architecture = (
        _artifact_json(db, project, analysis.steps["architecture"]) if "architecture" in analysis.steps else {}
    )
    if architecture is None:
        return _error(409, "artifact_integrity_failed", "The stored analysis summary failed integrity verification.")
    return {
        "analysis": _analysis_view(analysis),
        "snapshot": _snapshot_view(snapshot),
        "source_scope": "repository source"
        if snapshot.source_type in {"github", "archive"}
        else "Public markup/API specification or observation; server implementation unavailable",
        "overview": architecture.get("overview", {}),
        "coverage": architecture.get("coverage", {}),
        "technology_stack": architecture.get("technology_stack", [])[:50],
        "unknowns": architecture.get("unknowns", {}),
        "graph": analysis.stats.get("graph", {}),
        "note": (
            "Deterministic static analysis; no source executed. Completion requires the full workflow, "
            "not just a snapshot or partial report."
        ),
    }
