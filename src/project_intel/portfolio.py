"""Authorized, bounded portfolio reads and private navigation context. No inference or source acquisition."""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, aliased

from src.boom.engine.models import Task, WorkflowRun
from src.platform.models import AuditLog, Project, User
from src.platform.schemas.project import ProjectRead
from src.platform.services.errors import ConflictError
from src.project_intel.foundation import scoped_version
from src.project_intel.github import GitHubError, inspect_source_url, parse_repository_url
from src.project_intel.models import ProjectAnalysis, ProjectVisit, RepositorySnapshot, SnapshotFile

TOOLS = frozenset(
    {
        "overview",
        "understand",
        "repository",
        "intelligence",
        "code",
        "xray",
        "learn",
        "workflows",
        "quality",
        "recovery",
        "agents",
        "sandbox",
        "delivery",
        "secrets",
        "releases",
        "deployments",
        "artifacts",
        "bench",
    }
)


def record_visit(
    db: Session, *, project: Project, user: User, tool: str, version_id: str | None, observed_at: datetime
) -> dict[str, bool]:
    if project.is_archived:
        raise ConflictError("Restore this archived project before resuming work.")
    if tool not in TOOLS:
        raise ValueError("Unsupported project destination.")
    if version_id:
        scoped_version(db, project, version_id)
    now = datetime.now(UTC)
    observed_at = observed_at.replace(tzinfo=observed_at.tzinfo or UTC)
    if not -86400 <= (observed_at - now).total_seconds() <= 120:
        raise ValueError("Navigation timestamp is outside the accepted clock-skew window.")
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(ProjectVisit).values(
        user_id=user.id,
        project_id=project.id,
        tool=tool,
        version_id=version_id,
        observed_at=observed_at,
        last_opened_at=now,
    )
    statement = statement.on_conflict_do_update(
        index_elements=["user_id", "project_id"],
        set_={
            "tool": tool,
            "version_id": func.coalesce(version_id, ProjectVisit.version_id),
            "observed_at": observed_at,
            "last_opened_at": now,
        },
        where=ProjectVisit.observed_at < observed_at,
    )
    db.execute(statement)
    db.commit()
    return {"recorded": True}


def _latest(model: Any, partition: Any, *conditions: Any) -> Any:
    ranked = (
        select(
            model,
            func.row_number()
            .over(partition_by=partition, order_by=(model.created_at.desc(), model.id.desc()))
            .label("rank"),
        )
        .where(*conditions)
        .subquery()
    )
    return aliased(model, ranked), ranked


def portfolio_page(
    db: Session,
    *,
    organization_id: str,
    user: User,
    q: str = "",
    state: str = "all",
    language: str = "",
    archived: str = "active",
    sort: str = "activity",
    limit: int = 12,
    offset: int = 0,
    project_id: str | None = None,
) -> dict[str, Any]:
    snapshot, sr = _latest(
        RepositorySnapshot, RepositorySnapshot.project_id, RepositorySnapshot.organization_id == organization_id
    )
    analysis, ar = _latest(
        ProjectAnalysis, ProjectAnalysis.snapshot_id, ProjectAnalysis.organization_id == organization_id
    )
    run, rr = _latest(
        WorkflowRun,
        WorkflowRun.project_id,
        WorkflowRun.organization_id == organization_id,
        WorkflowRun.workflow_type == "repository_analysis",
    )
    visit = aliased(ProjectVisit)
    activity_at = Project.updated_at.expression
    for timestamp in (run.updated_at, snapshot.created_at, visit.last_opened_at):
        activity_at = case((timestamp > activity_at, timestamp), else_=activity_at)
    state_expr = case(
        (run.status == "pending", "queued"),
        (run.status.in_(["running", "cancelling", "waiting_approval", "failed", "cancelled"]), run.status),
        (analysis.status == "ready", "ready"),
        (analysis.status.is_not(None), analysis.status),
        (snapshot.id.is_not(None), "pending_analysis"),
        else_="needs_source",
    )
    base = (
        select(Project, snapshot, analysis, run, visit, state_expr.label("analysis_state"))
        .select_from(Project)
        .outerjoin(snapshot, (snapshot.project_id == Project.id) & (sr.c.rank == 1))
        .outerjoin(
            analysis, (analysis.snapshot_id == snapshot.id) & (analysis.project_id == Project.id) & (ar.c.rank == 1)
        )
        .outerjoin(run, (run.project_id == Project.id) & (rr.c.rank == 1))
        .outerjoin(visit, (visit.project_id == Project.id) & (visit.user_id == user.id))
        .where(Project.organization_id == organization_id)
    )
    collection = base
    if project_id is not None:
        base = base.where(Project.id == project_id)
        collection = base
    if archived != "all":
        collection = collection.where(
            Project.archived_at.is_(None) if archived == "active" else Project.archived_at.is_not(None)
        )
    summary_rows = db.execute(
        collection.with_only_columns(state_expr.label("state"), func.count()).group_by(state_expr)
    ).all()
    summary = {str(key): int(count) for key, count in summary_rows}
    summary["total"] = sum(summary.values())
    filtered = collection
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_").lower()
        pattern = f"%{escaped}%"
        filtered = filtered.where(
            or_(
                func.lower(Project.name).like(pattern, escape="\\"),
                func.lower(Project.description).like(pattern, escape="\\"),
            )
        )
    if state != "all":
        filtered = filtered.where(state_expr == state)
    if language:
        filtered = filtered.where(
            select(SnapshotFile.id)
            .where(SnapshotFile.snapshot_id == snapshot.id, func.lower(SnapshotFile.language) == language.lower())
            .exists()
        )
    total = int(db.scalar(select(func.count()).select_from(filtered.subquery())) or 0)
    ordering = {
        "activity": (activity_at.desc(), Project.id),
        "updated": (Project.updated_at.desc(), Project.id),
        "name": (func.lower(Project.name), Project.id),
        "recent": (visit.last_opened_at.desc().nulls_last(), Project.updated_at.desc(), Project.id),
    }[sort]
    rows = db.execute(filtered.order_by(*ordering).limit(limit).offset(offset)).all()
    recent_rows = db.execute(
        base.where(Project.archived_at.is_(None), visit.id.is_not(None))
        .order_by(visit.last_opened_at.desc(), Project.id)
        .limit(6)
    ).all()
    attention_rows = db.execute(
        base.where(Project.archived_at.is_(None), state_expr.in_(["failed", "cancelled", "waiting_approval"]))
        .order_by(run.updated_at.desc(), Project.id)
        .limit(4)
    ).all()
    all_rows = list(rows) + list(recent_rows) + list(attention_rows)
    snapshot_ids = {row[1].id for row in all_rows if row[1]}
    run_ids = {row[3].id for row in all_rows if row[3]}
    preview: dict[str, list[dict[str, Any]]] = {}
    if snapshot_ids:
        files = (
            select(
                SnapshotFile.snapshot_id,
                SnapshotFile.path,
                SnapshotFile.language,
                func.row_number().over(partition_by=SnapshotFile.snapshot_id, order_by=SnapshotFile.path).label("rank"),
            )
            .where(SnapshotFile.snapshot_id.in_(snapshot_ids))
            .subquery()
        )
        for sid, path, lang in db.execute(
            select(files.c.snapshot_id, files.c.path, files.c.language).where(files.c.rank <= 12)
        ):
            preview.setdefault(sid, []).append({"path": path, "language": lang})
    stages: dict[str, list[dict[str, Any]]] = {}
    if run_ids:
        for rid, key, status in db.execute(
            select(Task.run_id, Task.key, Task.status)
            .where(Task.run_id.in_(run_ids))
            .order_by(Task.created_at, Task.key)
        ):
            stages.setdefault(rid, []).append({"key": key, "status": status})

    def entry(row: Any) -> dict[str, Any]:
        project, source, current_analysis, current_run, recent, current_state = row
        href = f"/projects/{project.id}"
        resume = href if not recent or recent.tool == "overview" else f"{href}/{recent.tool}"
        if recent and recent.version_id and recent.tool == "understand":
            resume += f"?version={recent.version_id}"
        return {
            "project": ProjectRead.model_validate(project).model_dump(mode="json"),
            "analysis_state": current_state,
            "source": None
            if not source
            else {
                "id": source.id,
                "source_type": source.source_type,
                "ref": source.ref,
                "commit_sha": source.commit_sha,
                "manifest_sha256": source.manifest_sha256,
                "file_count": source.file_count,
                "languages": source.languages,
                "created_at": source.created_at,
            },
            "analysis_id": current_analysis.id if current_analysis else None,
            "run": None
            if not current_run
            else {
                "id": current_run.id,
                "status": current_run.status,
                "updated_at": current_run.updated_at,
                "stages": stages.get(current_run.id, []),
                "error_code": current_run.error_code,
            },
            "preview": preview.get(source.id, []) if source else [],
            "recent": None
            if not recent
            else {
                "tool": recent.tool,
                "version_id": recent.version_id,
                "last_opened_at": recent.last_opened_at,
                "href": resume,
            },
        }

    activity = db.execute(
        select(AuditLog.action, AuditLog.project_id, Project.name, AuditLog.created_at)
        .join(Project, Project.id == AuditLog.project_id)
        .where(Project.organization_id == organization_id, AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(6)
    ).all()
    return {
        "items": [entry(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "summary": summary,
        "recent": [entry(row) for row in recent_rows],
        "attention": [entry(row) for row in attention_rows],
        "activity": [
            {"action": action, "project_id": pid, "project_name": name, "created_at": date}
            for action, pid, name, date in activity
        ],
    }


def classify_input(db: Session, *, organization_id: str, text: str) -> dict[str, Any]:
    """Classify without acquisition, inference, or recording arbitrary input in the database."""
    text = text.strip()
    kind = "intent"
    normalized = text
    if not text or any(ord(char) < 32 and char not in "\n\r\t" for char in text):
        raise ValueError("Enter a project URL, supported API specification or a project intention.")
    if text.startswith("{"):
        try:
            spec = json.loads(text)
        except ValueError as exc:
            raise ValueError("The API specification is not valid JSON.") from exc
        if not isinstance(spec, dict) or not (spec.get("openapi") or spec.get("swagger") == "2.0"):
            raise ValueError("Use a JSON OpenAPI or Swagger document.")
        kind = "api_specification"
    elif "://" in text or text.startswith(("github.com/", "www.")):
        parsed = inspect_source_url(text)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Use an HTTP(S) URL without embedded credentials.")
        if parsed.hostname.lower() == "github.com":
            try:
                normalized = parse_repository_url(text).url
            except GitHubError as exc:
                raise ValueError(exc.message) from exc
            kind = "github"
        elif any(part in parsed.path.lower() for part in ("/api", "openapi", "swagger")):
            kind = "api_url"
        else:
            kind = "website"
    duplicates = []
    if kind == "github":
        matches = db.execute(
            select(Project.id, Project.name, Project.archived_at)
            .join(RepositorySnapshot, RepositorySnapshot.project_id == Project.id)
            .where(
                Project.organization_id == organization_id,
                RepositorySnapshot.organization_id == organization_id,
                func.lower(RepositorySnapshot.repository_url).in_([normalized.lower(), normalized.lower() + ".git"]),
            )
            .distinct()
            .order_by(Project.id)
            .limit(5)
        ).all()
        duplicates = [{"id": pid, "name": name, "archived": date is not None} for pid, name, date in matches]
    return {"kind": kind, "normalized": normalized, "duplicates": duplicates, "fetched": False}
