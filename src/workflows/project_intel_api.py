"""
Project Intelligence API (Phase 5). Base: /v1/projects/{project_id}/repository

Every route needs the service API key and a platform user (ADR-012:
`dev_header` is an unverified development stub). Project membership is
checked on every route; ids from other projects return 404. All expensive
work runs in Boom (`repository_analysis@1`); these handlers only validate
input, store the upload and read results.
"""

import hashlib
import json
from threading import Lock
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import case, func, literal, select, union_all
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import RunRead, TaskSummary, get_registry
from src.boom.engine.models import Task, WorkflowRun
from src.config import get_settings
from src.llm.errors import LLMError
from src.llm.ollama_provider import DEFAULT_DIGEST, DEFAULT_MODEL, OllamaClient
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.artifacts import service as artifacts
from src.platform.models import Project, User
from src.platform.services import authorization
from src.platform.services.auth import get_current_user
from src.platform.services.errors import NotFoundError
from src.project_intel import graph
from src.project_intel.archive import ArchiveError, detect_format
from src.project_intel.evolution import functionality_changes, import_impact, relationship_changes
from src.project_intel.explanation import Explanation, requires_observation
from src.project_intel.foundation import (
    ProjectContext,
    SemanticView,
    SourceEvidence,
    resolve_context,
    scoped_analysis,
    semantic_view,
    source_evidence,
)
from src.project_intel.github import GitHubError, parse_repository_url, validate_ref
from src.project_intel.models import Finding, GraphNode, ProjectAnalysis, RepositorySnapshot, SnapshotFile
from src.project_intel.source import SourceUnavailable, excerpt
from src.quality.secrets import redact

from .local_explanation import WORKFLOW as EXPLANATION_WORKFLOW
from .local_explanation import ExplanationInput, ExplanationRequest, selected_evidence
from .project_intel import WORKFLOW

_EXPLANATION_ADMISSION = Lock()

router = APIRouter(
    prefix="/v1/projects/{project_id}/repository",
    dependencies=[Depends(require_api_key)],
    tags=["project-intelligence"],
)
IdempotencyKey = Header(default=None, alias="Idempotency-Key", max_length=255)
REPORTS = {
    "inventory": "inventory",
    "dependencies": "dependencies",
    "api-database": "api_db",
    "architecture": "architecture",
    "findings": "risks",
    "graph-summary": "graph",
    "docs-index": "report",
}


def _error(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "detail": detail})


def _run_view(db: Session, run: WorkflowRun) -> dict[str, Any]:
    tasks = list(db.query(Task).filter(Task.run_id == run.id).order_by(Task.created_at, Task.key))
    results = {t.key: t.result or {} for t in tasks}
    return {
        **RunRead.model_validate(run).model_dump(mode="json"),
        "tasks": [TaskSummary.model_validate(t).model_dump(mode="json") for t in tasks],
        "snapshot_id": results.get("import", {}).get("snapshot_id"),
        "reused_snapshot": results.get("import", {}).get("reused_snapshot"),
        "analysis_id": next((r.get("analysis_id") for r in results.values() if r.get("analysis_id")), None),
        "acquisition": results.get("import", {}).get("acquisition"),
    }


def _start(
    db: Session,
    registry: Registry,
    project: Project,
    user: User,
    run_input: dict[str, Any],
    key: str | None,
    response: Response,
) -> dict[str, Any] | JSONResponse:
    if run_input.get("source") in {"archive", "api"} and key:
        try:
            repeated = _upload_retry(db, project, key, run_input["source"], run_input["archive_sha256"])
        except engine.RunConflict as exc:
            return _error(409, "idempotency_conflict", str(exc))
        if repeated:
            response.status_code = 200
            return _run_view(db, repeated)
    try:
        run, created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=WORKFLOW,
            run_input=run_input,
            actor_id=user.id,
            idempotency_key=key,
        )
    except engine.RunConflict as exc:
        db.rollback()
        if run_input.get("source") in {"archive", "api"} and key:
            try:
                repeated = _upload_retry(db, project, key, run_input["source"], run_input["archive_sha256"])
            except engine.RunConflict:
                repeated = None
            if repeated:
                response.status_code = 200
                return _run_view(db, repeated)
        return _error(409, "idempotency_conflict", str(exc))
    response.status_code = 202 if created else 200
    return _run_view(db, run)


# ── Imports ─────────────────────────────────────────────────────────────────


class GitHubImport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repository_url: str = Field(min_length=10, max_length=300)
    ref: str | None = Field(default=None, max_length=200)
    credential_ref: str | None = Field(default=None, pattern=r"^secret:[0-9a-f-]{36}$")
    expected_commit_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")


@router.post("/imports/github", status_code=202)
def import_github(
    payload: GitHubImport,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = IdempotencyKey,
):
    try:
        if project.is_archived:
            return _error(409, "project_archived", "Restore the project before acquiring source.")
        repo = parse_repository_url(payload.repository_url)
        ref = validate_ref(payload.ref) if payload.ref else None
    except GitHubError as exc:
        return _error(422, exc.code.lower(), exc.message)
    if payload.credential_ref:
        from src.platform.secrets.service import SecretError

        from .acquisition import check_credential

        try:
            check_credential(db, project, user, payload.credential_ref)
        except SecretError as exc:
            return _error(exc.status, exc.code.lower(), exc.message)
    return _start(
        db,
        registry,
        project,
        user,
        {
            "source": "github",
            "repository_url": repo.url,
            "ref": ref,
            **({"credential_ref": payload.credential_ref} if payload.credential_ref else {}),
            **({"expected_commit_sha": payload.expected_commit_sha} if payload.expected_commit_sha else {}),
        },
        idempotency_key,
        response,
    )


@router.post("/imports/private")
def import_private(project: Project = Depends(get_authorized_project)):
    return _error(
        501,
        "private_repositories_unavailable",
        "Use the GitHub import endpoint with an authorized project-scoped managed repository credential "
        "reference. This legacy private-import endpoint does not accept credentials.",
    )


@router.post("/imports/archive", status_code=202)
async def import_archive(
    request: Request,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = IdempotencyKey,
):
    if project.is_archived:
        return _error(409, "project_archived", "Restore the project before acquiring source.")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in (
        "application/zip",
        "application/gzip",
        "application/x-gzip",
        "application/x-tar",
        "application/octet-stream",
    ):
        return _error(
            415,
            "unsupported_media_type",
            "Send the archive as the raw body (application/zip, application/gzip or application/x-tar).",
        )
    data = await request.body()  # bounded by MaxBodySizeMiddleware (PI_MAX_ARCHIVE_BYTES)
    if not data:
        return _error(422, "empty_archive", "The request body is empty.")
    if len(data) > get_settings().pi_max_archive_bytes:
        return _error(413, "payload_too_large", "The archive exceeds the upload limit.")
    try:
        fmt = detect_format(data)
    except ArchiveError as exc:
        return _error(422, exc.code.lower(), exc.message)
    if idempotency_key:
        try:
            repeated = _upload_retry(db, project, idempotency_key, "archive", hashlib.sha256(data).hexdigest())
        except engine.RunConflict as exc:
            return _error(409, "idempotency_conflict", str(exc))
        if repeated:
            response.status_code = 200
            return _run_view(db, repeated)
    row = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="repository_archive",
        name=f"repository-archive.{fmt}",
        data=data,
        media_type="application/zip"
        if fmt == "zip"
        else "application/gzip"
        if fmt == "tar.gz"
        else "application/x-tar",
        metadata={"format": fmt},
        created_by=user.id,
    )
    db.commit()
    return _start(
        db,
        registry,
        project,
        user,
        {"source": "archive", "archive_artifact_id": row.id, "archive_sha256": row.sha256},
        idempotency_key,
        response,
    )


def _upload_retry(db: Session, project: Project, key: str, source: str, sha256: str) -> WorkflowRun | None:
    previous = db.scalar(
        select(WorkflowRun).where(WorkflowRun.project_id == project.id, WorkflowRun.idempotency_key == key)
    )
    if previous is not None and (
        previous.workflow_type != WORKFLOW
        or previous.input.get("source") != source
        or previous.input.get("archive_sha256") != sha256
    ):
        raise engine.RunConflict("This idempotency key was already used with different source content.")
    return previous


def _import_run(db: Session, project: Project, run_id: str) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None or run.project_id != project.id or run.workflow_type != WORKFLOW:
        raise NotFoundError(f"Import {run_id} not found.")
    return run


@router.get("/imports")
def list_imports(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(WorkflowRun).where(WorkflowRun.project_id == project.id, WorkflowRun.workflow_type == WORKFLOW)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(WorkflowRun.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_run_view(db, r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/imports/{run_id}")
def get_import(run_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _run_view(db, _import_run(db, project, run_id))


@router.get("/version-history")
def version_history(
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(40, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Retain Git identity even when equal source bytes share one immutable snapshot."""
    rows = db.execute(
        select(WorkflowRun.id, Task.result)
        .join(Task, Task.run_id == WorkflowRun.id)
        .where(
            WorkflowRun.project_id == project.id,
            WorkflowRun.organization_id == project.organization_id,
            WorkflowRun.workflow_type == WORKFLOW,
            Task.key == "import",
            Task.status == "succeeded",
        )
        .order_by(Task.updated_at.desc(), Task.id.desc())
        .limit(limit + 1)
        .offset(offset)
    ).all()
    items = []
    for run_id, result in rows[:limit]:
        if not result or not result.get("snapshot_id"):
            continue
        snapshot = _snapshot(db, project, result["snapshot_id"])
        observed = result.get("acquisition") or {}
        ref = observed.get("ref") or snapshot.ref
        items.append(
            {
                "import_id": run_id,
                "version_id": snapshot.id,
                "manifest_sha256": snapshot.manifest_sha256,
                "commit_sha": result.get("commit_sha") or snapshot.commit_sha,
                "ref": ref,
                "ref_kind": "tag"
                if (ref or "").startswith("refs/tags/")
                else "branch"
                if (ref or "").startswith("refs/heads/")
                else "unspecified",
                "observed_at": observed.get("observed_at") or snapshot.created_at.isoformat(),
                "new_content": not result.get("reused_snapshot", False),
            }
        )
    response.headers["Cache-Control"] = "private, no-store"
    return {"items": items, "has_more": len(rows) > limit, "offset": offset, "limit": limit}


@router.post("/imports/{run_id}/cancel")
def cancel_import(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    run = _import_run(db, project, run_id)
    authorization.require_initiator_or_admin(db, project=project, user=user, created_by=run.created_by, action="cancel")
    try:
        engine.cancel_run(db, registry, run.id, actor=f"user:{user.id}")
    except engine.InvalidRunState as exc:
        return _error(409, "invalid_run_state", str(exc))
    db.expire_all()
    return _run_view(db, _import_run(db, project, run_id))


# ── Snapshots ───────────────────────────────────────────────────────────────


def _snapshot(db: Session, project: Project, snapshot_id: str) -> RepositorySnapshot:
    snap = db.get(RepositorySnapshot, snapshot_id)
    if snap is None or snap.project_id != project.id:
        raise NotFoundError(f"Snapshot {snapshot_id} not found.")
    return snap


def _snapshot_view(s: RepositorySnapshot) -> dict[str, Any]:
    return {
        "id": s.id,
        "source_type": s.source_type,
        "repository_url": s.repository_url,
        "default_branch": s.default_branch,
        "ref": s.ref,
        "commit_sha": s.commit_sha,
        "manifest_sha256": s.manifest_sha256,
        "manifest_artifact_id": s.manifest_artifact_id,
        "archive_sha256": s.archive_sha256,
        "file_count": s.file_count,
        "total_bytes": s.total_bytes,
        "languages": s.languages,
        "skipped": s.skipped,
        "status": s.status,
        "import_run_id": s.import_run_id,
        "created_at": s.created_at.isoformat(),
    }


@router.get("/snapshots")
def list_snapshots(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(RepositorySnapshot).where(RepositorySnapshot.project_id == project.id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(RepositorySnapshot.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_snapshot_view(s) for s in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(snapshot_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _snapshot_view(_snapshot(db, project, snapshot_id))


@router.get("/snapshots/{snapshot_id}/files")
def get_files(
    snapshot_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    language: str | None = Query(None, max_length=30),
    category: str | None = Query(None, max_length=30),
    path_prefix: str | None = Query(None, max_length=500),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    snap = _snapshot(db, project, snapshot_id)
    stmt = select(SnapshotFile).where(SnapshotFile.snapshot_id == snap.id)
    if language:
        stmt = stmt.where(SnapshotFile.language == language)
    if category:
        stmt = stmt.where(SnapshotFile.category == category)
    if path_prefix:
        stmt = stmt.where(SnapshotFile.path.startswith(path_prefix, autoescape=True))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(SnapshotFile.path).limit(limit).offset(offset)).scalars()
    return {
        "items": [
            {
                "path": f.path,
                "sha256": f.sha256,
                "size_bytes": f.size_bytes,
                "language": f.language,
                "category": f.category,
                "line_count": f.line_count,
                "content_status": f.content_status,
            }
            for f in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


class SourceExcerpt(BaseModel):
    path: str
    sha256: str
    language: str
    start_line: int
    total_lines: int
    lines: list[str]


@router.get("/snapshots/{snapshot_id}/source", response_model=SourceExcerpt)
def source_excerpt(
    snapshot_id: str,
    response: Response,
    path: str = Query(min_length=1, max_length=500),
    start_line: int = Query(1, ge=1),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    try:
        result = excerpt(db, project, snapshot_id, path, start_line)
    except SourceUnavailable as exc:
        return _error(exc.status, exc.code, exc.detail)
    response.headers["Cache-Control"] = "private, no-store"
    return SourceExcerpt.model_validate(result)


@router.get("/snapshots/{snapshot_id}/context", response_model=ProjectContext)
def shared_context(
    snapshot_id: str,
    response: Response,
    analysis_id: str | None = Query(None, min_length=36, max_length=36),
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    return resolve_context(db, project, user, snapshot_id, analysis_id)


@router.get("/snapshots/{snapshot_id}/analyses/{analysis_id}/semantic", response_model=SemanticView)
def shared_semantics(
    snapshot_id: str,
    analysis_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(120, ge=1, le=200),
    focus: str | None = Query(None, pattern=r"^[a-f0-9]{24}$"),
    include_context: bool = False,
):
    return semantic_view(
        db, scoped_analysis(db, project, snapshot_id, analysis_id), limit, focus, include_context=include_context
    )


@router.get("/snapshots/{snapshot_id}/analyses/{analysis_id}/evidence/{symbol_id}", response_model=SourceEvidence)
def shared_evidence(
    snapshot_id: str,
    analysis_id: str,
    symbol_id: str,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    start_line: int | None = Query(None, ge=1, le=1_000_000),
):
    analysis = scoped_analysis(db, project, snapshot_id, analysis_id)
    try:
        result = source_evidence(db, project, analysis, symbol_id, start_line)
    except SourceUnavailable as error:
        return _error(error.status, error.code, error.detail)
    response.headers["Cache-Control"] = "private, no-store"
    return result


class LocalAvailability(BaseModel):
    available: bool
    model: str = DEFAULT_MODEL
    digest: str | None = None


@router.get("/local-ai", response_model=LocalAvailability)
def local_availability(_project: Project = Depends(get_authorized_project)):
    try:
        return LocalAvailability(available=True, digest=OllamaClient().installed_digest())
    except LLMError:
        return LocalAvailability(available=False)


class ExplanationJob(BaseModel):
    id: str
    version_id: str
    analysis_id: str
    status: str
    error_code: str | None
    error_message: str | None
    result: Explanation | None
    cached: bool = False


def _explanation_view(run: WorkflowRun, *, cached: bool = False) -> ExplanationJob:
    result = None
    if run.status == "completed":
        result = (run.tasks[0].result or {}).get("explanation")
    task = run.tasks[0]
    parsed = None
    invalid = False
    if run.status == "completed":
        try:
            parsed = Explanation.model_validate(result)
            scope = (run.project_id, run.input["version_id"], run.input["analysis_id"])
            invalid = not parsed.evidence or any(
                (record.project_id, record.version_id, record.analysis_id) != scope for record in parsed.evidence
            )
            invalid = invalid or bool(run.input.get("code_kind") and parsed.teaching is None)
            invalid = invalid or bool(
                run.input.get("code_kind") == "interview"
                and (parsed.teaching is None or not parsed.teaching.study_question)
            )
            citations = {record.id for record in parsed.evidence}
            invalid = invalid or any(
                not claim.evidence_ids or not set(claim.evidence_ids) <= citations
                for claim in [*parsed.claims, *([parsed.teaching.next_reading] if parsed.teaching else [])]
            )
        except ValidationError:
            invalid = True
        if invalid:
            parsed = None
    return ExplanationJob(
        id=run.id,
        version_id=run.input["version_id"],
        analysis_id=run.input["analysis_id"],
        status="failed" if invalid else run.status,
        error_code="EXPLANATION_INTEGRITY" if invalid else task.error_code or run.error_code,
        error_message="Stored explanation failed source-scope validation."
        if invalid
        else task.error_message or run.error_message,
        result=parsed,
        cached=cached,
    )


@router.post("/explanations", status_code=202, response_model=ExplanationJob)
def submit_explanation(
    payload: ExplanationRequest,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    analysis = scoped_analysis(db, project, payload.version_id, payload.analysis_id)
    try:
        evidence = selected_evidence(db, project, analysis, payload, user.id)
    except SourceUnavailable as error:
        return _error(error.status, error.code, error.detail)
    from src.project_intel.explanation import INDEX_VERSION, PROMPT_VERSION
    from src.project_intel.understanding import PROMPT_VERSION as UNDERSTANDING_PROMPT_VERSION

    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "project": project.id,
                "snapshot": analysis.snapshot_id,
                "analysis": analysis.id,
                "engine": analysis.analyzer_version,
                "schema": 1,
                "prompt": PROMPT_VERSION,
                "understanding_prompt": UNDERSTANDING_PROMPT_VERSION,
                "index": INDEX_VERSION,
                "model": DEFAULT_MODEL,
                "digest": DEFAULT_DIGEST,
                "objective": project.description,
                "request": payload.model_dump(exclude={"regenerate", "cached_only"}),
                "evidence": [item.model_dump(mode="json") for item in evidence],
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    data = ExplanationInput(
        **payload.model_dump(exclude={"regenerate", "cached_only"}), cache_identity=fingerprint
    ).model_dump()
    if redact(payload.question) != payload.question:
        return _error(422, "sensitive_question", "Remove detected credentials from the question.")
    if requires_observation(payload.question):
        return _error(
            422,
            "observation_unavailable",
            "This version has static source only. Ask what the source declares or does.",
        )
    with _EXPLANATION_ADMISSION:
        if not payload.regenerate and (
            payload.purpose != "source" or payload.code_kind is not None or payload.cached_only or payload.guide_mode
        ):
            completed = db.scalars(
                select(WorkflowRun)
                .where(
                    WorkflowRun.workflow_type == EXPLANATION_WORKFLOW,
                    WorkflowRun.project_id == project.id,
                    WorkflowRun.organization_id == project.organization_id,
                    WorkflowRun.created_by == user.id,
                    WorkflowRun.status == "completed",
                )
                .order_by(WorkflowRun.created_at.desc(), WorkflowRun.id)
                .limit(100)
            )
            for previous in completed:
                if previous.input.get("cache_identity") == fingerprint:
                    try:
                        view = _explanation_view(previous, cached=True)
                    except ValidationError:
                        continue
                    expected = {item.id: item.model_dump(mode="json") for item in evidence}
                    if view.result is None or any(
                        record.model_dump(mode="json") != expected.get(record.id) for record in view.result.evidence
                    ):
                        continue
                    cited = {record.id for record in view.result.evidence}
                    if (
                        view.result.prompt_version != PROMPT_VERSION
                        or view.result.index_version != INDEX_VERSION
                        or any(
                            not claim.evidence_ids or not set(claim.evidence_ids) <= cited
                            for claim in [
                                *view.result.claims,
                                *([view.result.teaching.next_reading] if view.result.teaching else []),
                            ]
                        )
                    ):
                        continue
                    if view.result and (
                        view.result.model is None
                        or (view.result.model == DEFAULT_MODEL and view.result.model_digest == DEFAULT_DIGEST)
                    ):
                        response.status_code = 200
                        return view
        if payload.cached_only:
            return _error(
                409, "no_compatible_explanation", "No compatible saved explanation exists for this source and context."
            )
        pending = list(
            db.scalars(
                select(WorkflowRun)
                .where(
                    WorkflowRun.workflow_type == EXPLANATION_WORKFLOW,
                    WorkflowRun.status.in_(("pending", "running", "cancelling")),
                )
                .limit(8)
            )
        )
        for run in pending:
            if run.project_id == project.id and run.created_by == user.id and run.input == data:
                return _explanation_view(run)
        if len(pending) >= 8:
            return _error(429, "local_queue_full", "The local model queue is full. Try again later.")
        run, _ = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=EXPLANATION_WORKFLOW,
            run_input=data,
            actor_id=user.id,
        )
        return _explanation_view(run)


def _find_explanation(db: Session, project: Project, run_id: str) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None or (run.project_id, run.organization_id, run.workflow_type) != (
        project.id,
        project.organization_id,
        EXPLANATION_WORKFLOW,
    ):
        raise NotFoundError("Explanation not found in this project.")
    return run


def _current_explanation(db: Session, project: Project, run: WorkflowRun) -> ExplanationJob:
    """Saved source never bypasses present withholding or content-integrity checks."""
    from src.project_intel.source import verified_content

    view = _explanation_view(run)
    if view.result is None:
        return view
    try:
        analysis = scoped_analysis(db, project, view.version_id, view.analysis_id)
        proofs = view.result.evidence
        paths = {proof.path for proof in proofs}
        if len(proofs) > 8 or len(paths) > 8:
            raise SourceUnavailable(409, "explanation_integrity", "Stored explanation exceeds evidence limits.")
        files = {
            file.path: file
            for file in db.scalars(
                select(SnapshotFile).where(
                    SnapshotFile.snapshot_id == analysis.snapshot_id,
                    SnapshotFile.path.in_(paths),
                )
            )
        }
        nodes = {
            node.node_id: node
            for node in db.scalars(
                select(GraphNode).where(
                    GraphNode.analysis_id == analysis.id,
                    GraphNode.node_id.in_({proof.symbol_id for proof in proofs}),
                )
            )
        }
        contents = {path: verified_content(project, file).splitlines() for path, file in files.items()}
        for proof in proofs:
            file = files.get(proof.path)
            node = nodes.get(proof.symbol_id)
            if (
                file is None
                or node is None
                or node.path != proof.path
                or file.id != proof.file_id
                or file.sha256 != proof.sha256
                or proof.producer_version != analysis.analyzer_version
                or proof.start_line < 1
                or proof.end_line < proof.start_line
                or contents[proof.path][proof.start_line - 1 : proof.end_line] != proof.lines
            ):
                raise SourceUnavailable(409, "explanation_integrity", "Stored source evidence is no longer verifiable.")
    except (SourceUnavailable, NotFoundError):
        return view.model_copy(
            update={
                "status": "failed",
                "error_code": "SOURCE_UNAVAILABLE",
                "error_message": "The saved explanation's source is unavailable or no longer verifiable.",
                "result": None,
            }
        )
    return view


@router.get("/explanations/{run_id}", response_model=ExplanationJob)
def get_explanation(
    run_id: str,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    return _current_explanation(db, project, _find_explanation(db, project, run_id))


@router.post("/explanations/{run_id}/cancel", response_model=ExplanationJob)
def cancel_explanation(
    run_id: str,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    run = _find_explanation(db, project, run_id)
    authorization.require_initiator_or_admin(db, project=project, user=user, created_by=run.created_by, action="cancel")
    try:
        engine.cancel_run(db, registry, run.id, actor=f"user:{user.id}")
    except engine.InvalidRunState as error:
        return _error(409, "invalid_run_state", str(error))
    db.expire_all()
    return _current_explanation(db, project, _find_explanation(db, project, run_id))


@router.get("/snapshots/{snapshot_id}/analyses")
def snapshot_analyses(
    snapshot_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    snap = _snapshot(db, project, snapshot_id)
    rows = db.execute(
        select(ProjectAnalysis)
        .where(ProjectAnalysis.snapshot_id == snap.id)
        .order_by(ProjectAnalysis.created_at.desc())
    ).scalars()
    return {"items": [_analysis_view(a) for a in rows]}


# ── Analyses and reports ────────────────────────────────────────────────────


@router.get("/relationship-comparison")
def compare_relationships(
    response: Response,
    baseline: str = Query(min_length=36, max_length=36),
    candidate: str = Query(min_length=36, max_length=36),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    before, after = _snapshot(db, project, baseline), _snapshot(db, project, candidate)
    analyses = []
    for snapshot in (before, after):
        analysis = db.scalar(
            select(ProjectAnalysis)
            .where(
                ProjectAnalysis.project_id == project.id,
                ProjectAnalysis.snapshot_id == snapshot.id,
                ProjectAnalysis.status == "ready",
            )
            .order_by(ProjectAnalysis.created_at.desc(), ProjectAnalysis.id.desc())
            .limit(1)
        )
        if analysis is None:
            return _error(
                409, "ANALYSIS_REQUIRED", "Both snapshots need a completed analysis to compare relationships."
            )
        analyses.append(analysis)
    if analyses[0].analyzer_version != analyses[1].analyzer_version:
        return _error(
            409,
            "ANALYZER_MISMATCH",
            "Analyze both snapshots with the same analyzer version before comparing relationships.",
        )
    response.headers["Cache-Control"] = "private, no-store"
    return {
        **relationship_changes(db, analyses[0], analyses[1], limit, offset),
        "functionality": functionality_changes(db, analyses[0], analyses[1], limit),
    }


@router.get("/comparison")
def compare_snapshots(
    response: Response,
    baseline: str = Query(min_length=36, max_length=36),
    candidate: str = Query(min_length=36, max_length=36),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    before = _snapshot(db, project, baseline)
    after = _snapshot(db, project, candidate)
    old = select(SnapshotFile).where(SnapshotFile.snapshot_id == before.id).subquery()
    new = select(SnapshotFile).where(SnapshotFile.snapshot_id == after.id).subquery()
    changed = (
        old.c.sha256.is_distinct_from(new.c.sha256)
        | (old.c.content_status.is_distinct_from(new.c.content_status))
        | old.c.size_bytes.is_distinct_from(new.c.size_bytes)
    )
    updates = (
        select(
            new.c.path.label("path"),
            case((old.c.id.is_(None), "added"), else_="modified").label("change"),
            old.c.sha256.label("before_sha256"),
            new.c.sha256.label("after_sha256"),
        )
        .select_from(new.outerjoin(old, new.c.path == old.c.path))
        .where(old.c.id.is_(None) | changed)
    )
    removals = (
        select(
            old.c.path,
            literal("removed").label("change"),
            old.c.sha256.label("before_sha256"),
            new.c.sha256.label("after_sha256"),
        )
        .select_from(old.outerjoin(new, old.c.path == new.c.path))
        .where(new.c.id.is_(None))
    )
    changes = union_all(updates, removals).subquery()
    counts = {
        kind: count for kind, count in db.execute(select(changes.c.change, func.count()).group_by(changes.c.change))
    }
    rows = db.execute(select(changes).order_by(changes.c.path).limit(limit).offset(offset)).mappings().all()
    paths = [row["path"] for row in rows]
    impacts = {}
    for label, snapshot in [("baseline", before), ("candidate", after)]:
        analysis = db.scalar(
            select(ProjectAnalysis)
            .where(
                ProjectAnalysis.snapshot_id == snapshot.id,
                ProjectAnalysis.project_id == project.id,
                ProjectAnalysis.organization_id == project.organization_id,
                ProjectAnalysis.status == "ready",
            )
            .order_by(ProjectAnalysis.created_at.desc(), ProjectAnalysis.id.desc())
            .limit(1)
        )
        impacts[label] = import_impact(db, analysis, paths) if analysis is not None else None
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "baseline": before.id,
        "candidate": after.id,
        "items": [dict(row) for row in rows],
        "counts": counts,
        "total": sum(counts.values()),
        "limit": limit,
        "offset": offset,
        "direct_import_impact": impacts,
        "note": "Inventory comparison. Excluded content has no hash and cannot be compared byte for byte.",
    }


def _analysis(db: Session, project: Project, analysis_id: str) -> ProjectAnalysis:
    a = db.get(ProjectAnalysis, analysis_id)
    if a is None or a.project_id != project.id:
        raise NotFoundError(f"Analysis {analysis_id} not found.")
    return a


def _analysis_view(a: ProjectAnalysis) -> dict[str, Any]:
    return {
        "id": a.id,
        "snapshot_id": a.snapshot_id,
        "analyzer_version": a.analyzer_version,
        "status": a.status,
        "steps": a.steps,
        "stats": a.stats,
        "run_id": a.run_id,
        "created_at": a.created_at.isoformat(),
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
    }


@router.get("/analyses")
def list_analyses(
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(ProjectAnalysis).where(ProjectAnalysis.project_id == project.id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(ProjectAnalysis.created_at.desc()).limit(limit).offset(offset)).scalars()
    return {"items": [_analysis_view(a) for a in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    return _analysis_view(_analysis(db, project, analysis_id))


def _artifact_json(db: Session, project: Project, artifact_id: str | None) -> Any:
    row = artifacts.get_for_project(db, project.id, artifact_id) if artifact_id else None
    if row is None:
        raise NotFoundError("This report is not available (yet).")
    try:
        content = artifacts.read(db, row).data
    except artifacts.ArtifactIntegrityError:
        return None
    return json.loads(content)


@router.get("/analyses/{analysis_id}/reports/{kind}")
def get_report(
    analysis_id: str,
    kind: Literal[
        "inventory", "dependencies", "api-database", "architecture", "findings", "graph-summary", "docs-index"
    ],
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    a = _analysis(db, project, analysis_id)
    content = _artifact_json(db, project, (a.steps or {}).get(REPORTS[kind]))
    if content is None:
        return _error(409, "artifact_integrity_failed", "The stored report failed integrity verification.")
    if isinstance(content, dict):
        content.pop("_module_edges", None)
    return content


@router.get("/analyses/{analysis_id}/findings")
def get_findings(
    analysis_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    severity: Literal["high", "medium", "low", "info"] | None = None,
    category: str | None = Query(None, max_length=30),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    a = _analysis(db, project, analysis_id)
    stmt = select(Finding).where(Finding.analysis_id == a.id)
    if severity:
        stmt = stmt.where(Finding.severity == severity)
    if category:
        stmt = stmt.where(Finding.category == category)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Finding.severity, Finding.rule, Finding.finding_id).limit(limit).offset(offset)
    ).scalars()
    return {
        "items": [
            {
                "id": f.finding_id,
                "rule": f.rule,
                "category": f.category,
                "severity": f.severity,
                "confidence": f.confidence,
                "title": f.title,
                "description": f.description,
                "recommendation": f.recommendation,
                "evidence": f.evidence,
                "static_indicator": True,
            }
            for f in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "note": "Static indicators, not confirmed vulnerabilities; secret-like values are redacted.",
    }


@router.get("/analyses/{analysis_id}/docs")
def list_docs(analysis_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    a = _analysis(db, project, analysis_id)
    return {
        "items": [
            {"name": name, "artifact_id": aid} for name, aid in sorted(((a.stats or {}).get("docs") or {}).items())
        ]
    }


@router.get("/analyses/{analysis_id}/docs/{name}", response_class=PlainTextResponse)
def get_doc(
    analysis_id: str, name: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    a = _analysis(db, project, analysis_id)
    artifact_id = ((a.stats or {}).get("docs") or {}).get(name)
    row = artifacts.get_for_project(db, project.id, artifact_id) if artifact_id else None
    if row is None:
        raise NotFoundError(f"Document {name} not found.")
    try:
        text = artifacts.read(db, row).data.decode("utf-8")
    except artifacts.ArtifactIntegrityError:
        return _error(409, "artifact_integrity_failed", "The stored document failed integrity verification.")
    return PlainTextResponse(
        text, media_type="text/markdown; charset=utf-8", headers={"X-Content-Type-Options": "nosniff"}
    )


# ── Project X-Ray graph ─────────────────────────────────────────────────────


def _ready_analysis(db: Session, project: Project, analysis_id: str) -> ProjectAnalysis:
    a = _analysis(db, project, analysis_id)
    if "graph" not in (a.steps or {}):
        raise NotFoundError("The graph for this analysis is not available yet.")
    return a


def _kinds(value: str | None, allowed: tuple[str, ...]) -> list[str] | None:
    if not value:
        return None
    kinds = [k.strip() for k in value.split(",") if k.strip()]
    return [k for k in kinds if k in allowed] or ["__none__"]


@router.get("/analyses/{analysis_id}/graph")
def get_graph(
    analysis_id: str,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
    node_kinds: str | None = Query(None, max_length=300),
    edge_kinds: str | None = Query(None, max_length=300),
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, min_length=1, max_length=200),
    path_prefix: str | None = Query(None, min_length=1, max_length=500),
):
    a = _ready_analysis(db, project, analysis_id)
    nodes, total = graph.query_nodes(
        db,
        a.id,
        kinds=_kinds(node_kinds, graph.NODE_KINDS),
        search=q,
        limit=limit,
        offset=offset,
        path_prefix=path_prefix,
    )
    ids = {n["id"] for n in nodes}
    edges = graph.query_edges(
        db, a.id, kinds=_kinds(edge_kinds, graph.EDGE_KINDS), node_ids=ids, limit=limit * 4, offset=0
    )
    return {
        "schema": "buildsphere.project-xray/1",
        "analysis_id": a.id,
        "snapshot_id": a.snapshot_id,
        "analyzer_version": a.analyzer_version,
        "nodes": nodes,
        "edges": edges,
        "total_nodes": total,
        "limit": limit,
        "offset": offset,
        "statistics": (a.stats or {}).get("graph"),
    }


@router.get("/analyses/{analysis_id}/graph/stats")
def graph_stats(analysis_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)):
    a = _ready_analysis(db, project, analysis_id)
    return {"analysis_id": a.id, "snapshot_id": a.snapshot_id, **((a.stats or {}).get("graph") or {})}


@router.get("/analyses/{analysis_id}/graph/search")
def graph_search(
    analysis_id: str,
    q: str = Query(min_length=1, max_length=200),
    kinds: str | None = Query(None, max_length=300),
    limit: int = Query(50, ge=1, le=500),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    a = _ready_analysis(db, project, analysis_id)
    nodes, total = graph.query_nodes(db, a.id, kinds=_kinds(kinds, graph.NODE_KINDS), search=q, limit=limit, offset=0)
    return {"items": nodes, "total": total}


@router.get("/analyses/{analysis_id}/graph/nodes/{node_id}")
def graph_node(
    analysis_id: str, node_id: str, project: Project = Depends(get_authorized_project), db: Session = Depends(get_db)
):
    a = _ready_analysis(db, project, analysis_id)
    result = graph.traverse(db, a.id, node_id, depth=1, edge_kinds=None, direction="both", max_nodes=500)
    if result is None:
        raise NotFoundError(f"Node {node_id} not found.")
    root = next(n for n in result["nodes"] if n["id"] == node_id)
    return {
        "node": root,
        "edges": result["edges"],
        "neighbors": [n for n in result["nodes"] if n["id"] != node_id],
        "truncated": result["truncated"],
    }


@router.get("/analyses/{analysis_id}/graph/path")
def graph_path(
    analysis_id: str,
    source: str = Query(min_length=1, max_length=40),
    target: str = Query(min_length=1, max_length=40),
    depth: int = Query(4, ge=1),
    direction: Literal["out", "in", "both"] = "out",
    edge_kinds: str | None = Query(None, max_length=300),
    max_nodes: int = Query(500, ge=1, le=2000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    analysis = _ready_analysis(db, project, analysis_id)
    limit = get_settings().pi_max_traversal_depth
    if depth > limit:
        return _error(422, "depth_limit_exceeded", f"Maximum traversal depth is {limit}.")
    if edge_kinds and any(kind.strip() not in graph.EDGE_KINDS for kind in edge_kinds.split(",")):
        return _error(422, "invalid_relationship_kind", "Select supported stored relationship kinds.")
    result = graph.find_path(
        db,
        analysis.id,
        source,
        target,
        depth=depth,
        edge_kinds=_kinds(edge_kinds, graph.EDGE_KINDS),
        direction=direction,
        max_nodes=max_nodes,
    )
    if result is None:
        raise NotFoundError("Path endpoints were not found in this analysis.")
    return {**result, "analysis_id": analysis.id, "version_id": analysis.snapshot_id}


@router.get("/analyses/{analysis_id}/graph/traverse")
def graph_traverse(
    analysis_id: str,
    start: str = Query(min_length=1, max_length=40),
    depth: int = Query(2, ge=1),
    direction: Literal["out", "in", "both"] = "out",
    edge_kinds: str | None = Query(None, max_length=300),
    max_nodes: int = Query(500, ge=1, le=2000),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    a = _ready_analysis(db, project, analysis_id)
    limit = get_settings().pi_max_traversal_depth
    if depth > limit:
        return _error(422, "depth_limit_exceeded", f"Maximum traversal depth is {limit}.")
    result = graph.traverse(
        db,
        a.id,
        start,
        depth=depth,
        edge_kinds=_kinds(edge_kinds, graph.EDGE_KINDS),
        direction=direction,
        max_nodes=max_nodes,
    )
    if result is None:
        raise NotFoundError(f"Node {start} not found.")
    return result
