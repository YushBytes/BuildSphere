"""Read-only, bounded projections of immutable inventory and verified source."""

import re
from time import monotonic

from sqlalchemy import case, func, literal, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from src.platform.models import Project
from src.platform.services.errors import NotFoundError

from .graph import node_view
from .models import GraphNode, ProjectAnalysis, SnapshotFile
from .source import SourceUnavailable, read_source, verified_content
from .xray import normalized_prefix


def directory(db: Session, analysis: ProjectAnalysis, prefix: str, limit: int, offset: int, focus: str = "") -> dict:
    prefix = normalized_prefix(prefix)
    relative = func.substr(SnapshotFile.path, len(prefix) + 1)
    slash = func.strpos(relative, "/") if db.get_bind().dialect.name == "postgresql" else func.instr(relative, "/")
    child = case((slash > 0, func.substr(relative, 1, slash - 1)), else_=relative)
    kind = case((slash > 0, literal("directory")), else_=literal("file"))
    grouped = (
        select(
            child.label("name"),
            kind.label("kind"),
            func.count().label("files"),
            func.min(SnapshotFile.language).label("language"),
            func.min(SnapshotFile.category).label("category"),
            func.min(SnapshotFile.content_status).label("content_status"),
            func.sum(SnapshotFile.size_bytes).label("size_bytes"),
        )
        .where(SnapshotFile.snapshot_id == analysis.snapshot_id, SnapshotFile.path.startswith(prefix, autoescape=True))
        .group_by(child, kind)
        .subquery()
    )
    total = db.scalar(select(func.count()).select_from(grouped)) or 0
    items = [
        {
            **dict(row),
            "path": prefix + row["name"],
            **({"language": None, "category": None, "content_status": None} if row["kind"] == "directory" else {}),
        }
        for row in db.execute(
            select(grouped)
            .order_by(
                case((grouped.c.name == focus.removeprefix(prefix).split("/")[0], 0), else_=1),
                grouped.c.kind,
                grouped.c.name,
            )
            .offset(offset)
            .limit(limit)
        ).mappings()
    ]
    return {"prefix": prefix, "items": items, "total": total, "offset": offset, "limit": limit}


def source_range(db: Session, project: Project, analysis: ProjectAnalysis, path: str, start: int, count: int) -> dict:
    record, source = read_source(db, project, analysis.snapshot_id, path)
    lines = source.splitlines()
    if start > max(1, len(lines)):
        raise SourceUnavailable(422, "invalid_source_range", "The requested line is outside the available source.")
    selected = lines[start - 1 : start - 1 + count]
    clipped = [start + index for index, line in enumerate(selected) if len(line) > 4096]
    return {
        "path": path,
        "sha256": record.sha256,
        "language": record.language,
        "category": record.category,
        "size_bytes": record.size_bytes,
        "content_status": record.content_status,
        "total_lines": len(lines),
        "start_line": start,
        "end_line": start + len(selected) - 1,
        "lines": [line[:4096] for line in selected],
        "clipped_lines": clipped,
        "complete": start == 1 and len(selected) == len(lines) and not clipped,
        "range_limit": count,
        "file_byte_limit": 256 * 1024,
    }


def outline(db: Session, analysis: ProjectAnalysis, path: str, limit: int, offset: int) -> dict:
    file = db.scalar(
        select(SnapshotFile.id).where(SnapshotFile.snapshot_id == analysis.snapshot_id, SnapshotFile.path == path)
    )
    if file is None:
        raise NotFoundError("File not found in this immutable version.")
    query = select(GraphNode).where(GraphNode.analysis_id == analysis.id, GraphNode.path == path)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by((GraphNode.kind == "file").desc(), GraphNode.line_start, GraphNode.node_id)
        .offset(offset)
        .limit(limit)
    )
    return {
        "items": [node_view(row) for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
        "coverage": "Stored parser declarations only; absence does not prove absence of symbols or dynamic references.",
    }


def _matches(db, column, value, case_sensitive):
    if case_sensitive:
        locate = func.strpos if db.get_bind().dialect.name == "postgresql" else func.instr
        return locate(column, value) > 0
    return column.icontains(value, autoescape=True)


def search(
    db: Session,
    project: Project,
    analysis: ProjectAnalysis,
    *,
    query: str,
    mode: str,
    prefix: str,
    category: str,
    language: str,
    case_sensitive: bool,
    cursor: int,
    limit: int,
    file_path: str = "",
) -> dict:
    prefix = normalized_prefix(prefix)
    filters = [SnapshotFile.snapshot_id == analysis.snapshot_id, SnapshotFile.path.startswith(prefix, autoescape=True)]
    if file_path:
        filters.append(SnapshotFile.path == file_path)
    if category:
        filters.append(SnapshotFile.category == category)
    if language:
        filters.append(SnapshotFile.language == language)
    if mode == "symbol":
        statement = (
            select(GraphNode, SnapshotFile)
            .join(SnapshotFile, SnapshotFile.path == GraphNode.path)
            .where(
                GraphNode.analysis_id == analysis.id,
                *filters,
                _matches(db, GraphNode.name, query, case_sensitive),
            )
        )
        candidates = list(
            db.execute(
                statement.order_by(GraphNode.path, GraphNode.line_start, GraphNode.node_id)
                .offset(cursor)
                .limit(limit + 1)
            )
        )
        verified: dict[str, bool] = {}
        results = []
        scanned_bytes = 0
        processed = 0
        deadline = monotonic() + 1.0
        for node, file in candidates[:limit]:
            if processed and (
                monotonic() >= deadline
                or scanned_bytes + (0 if file.path in verified else file.size_bytes) > 2 * 1024 * 1024
            ):
                break
            processed += 1
            if file.path not in verified:
                scanned_bytes += min(file.size_bytes, 256 * 1024)
                try:
                    verified_content(project, file)
                    verified[file.path] = True
                except SourceUnavailable:
                    verified[file.path] = False
            if verified[file.path]:
                results.append({**node_view(node), "line": node.line_start, "excerpt": node.name})
        return {
            "items": results,
            "total": None,
            "next_cursor": cursor + processed if len(candidates) > processed else None,
            "scanned_files": len(verified),
            "scanned_bytes": scanned_bytes,
            "semantics": (
                "Stored parser symbols in verified available files; bounded page, not a complete reference index."
            ),
        }
    if mode == "discovery":
        stopwords = {
            "where",
            "what",
            "which",
            "how",
            "does",
            "the",
            "this",
            "that",
            "file",
            "files",
            "code",
            "implemented",
            "implement",
            "find",
            "show",
            "me",
            "is",
            "are",
            "for",
            "with",
            "project",
            "in",
            "of",
            "and",
            "from",
            "can",
            "you",
            "please",
        }
        terms = [
            term
            for term in dict.fromkeys(re.findall(r"[\w]{2,40}", query if case_sensitive else query.casefold()))
            if term.casefold() not in stopwords
        ][:8]
        concepts = {
            "authentication": ["auth", "login", "session", "oauth", "sign_in"],
            "authorization": ["auth", "permission", "access", "role"],
            "database": ["database", "model", "table", "sql", "db"],
            "persistence": ["database", "model", "table", "sql", "db"],
            "api": ["api", "route", "endpoint", "handler", "router"],
            "frontend": ["client", "fetch", "request", "api"],
            "backend": ["server", "route", "handler", "api"],
        }
        expanded = list(
            dict.fromkeys([*terms, *(value for term in terms for value in concepts.get(term.casefold(), []))])
        )[:20]
        if not expanded:
            return {
                "items": [],
                "total": 0,
                "next_cursor": None,
                "scanned_files": 0,
                "terms": [],
                "semantics": "Enter a source concept, filename or symbol.",
            }
        path_rank: ColumnElement[int] = literal(0)
        symbol_rank: ColumnElement[int] = literal(0)
        for term in expanded:
            path_rank = path_rank + case((_matches(db, SnapshotFile.path, term, case_sensitive), 3), else_=0)
            symbol_rank = symbol_rank + case((_matches(db, GraphNode.name, term, case_sensitive), 2), else_=0)
        if "api" in expanded:
            symbol_rank = symbol_rank + case((GraphNode.kind == "endpoint", 3), else_=0)
        if "database" in expanded:
            symbol_rank = symbol_rank + case((GraphNode.kind == "table", 3), else_=0)
        matches = (
            select(GraphNode.path.label("path"), func.max(symbol_rank).label("score"))
            .where(
                GraphNode.analysis_id == analysis.id,
                GraphNode.path.is_not(None),
                symbol_rank > 0,
            )
            .group_by(GraphNode.path)
            .subquery()
        )
        relevance = path_rank + func.coalesce(matches.c.score, 0)
        ranked = (
            select(SnapshotFile, relevance.label("rank"))
            .outerjoin(matches, matches.c.path == SnapshotFile.path)
            .where(
                *filters,
                relevance > 0,
            )
        )
        total = db.scalar(select(func.count()).select_from(ranked.subquery())) or 0
        file_results = db.execute(ranked.order_by(relevance.desc(), SnapshotFile.path).offset(cursor).limit(limit))
        return {
            "items": [
                {
                    "path": file.path,
                    "line": 1,
                    "excerpt": file.path,
                    "category": file.category,
                    "content_status": file.content_status,
                    "relevance": score,
                }
                for file, score in file_results
            ],
            "total": total,
            "next_cursor": cursor + limit if cursor + limit < total else None,
            "scanned_files": 0,
            "terms": expanded,
            "semantics": (
                "Deterministic concept-term expansion over actual paths and declarations; "
                "not embeddings or proof of feature implementation."
            ),
        }
    if mode == "path":
        match = _matches(db, SnapshotFile.path, query, case_sensitive)
        file_statement = select(SnapshotFile).where(*filters, match)
        total = db.scalar(select(func.count()).select_from(file_statement.subquery())) or 0
        file_rows = db.scalars(file_statement.order_by(SnapshotFile.path).offset(cursor).limit(limit))
        return {
            "items": [
                {
                    "path": row.path,
                    "line": 1,
                    "excerpt": row.path,
                    "category": row.category,
                    "content_status": row.content_status,
                }
                for row in file_rows
            ],
            "total": total,
            "next_cursor": cursor + limit if cursor + limit < total else None,
            "scanned_files": 0,
            "semantics": "Literal filename/path matching in the selected immutable inventory.",
        }
    # A cursor is a file index, never a client path or regex. Return every matching line
    # from each scanned file up to the explicit response cap; resume that file/line exactly.
    file_index, line_offset = divmod(cursor, 1000000)
    files = list(
        db.scalars(select(SnapshotFile).where(*filters).order_by(SnapshotFile.path).offset(file_index).limit(41))
    )
    items: list[dict] = []
    scanned = withheld = scanned_bytes = 0
    deadline = monotonic() + 1.0
    needle = query if case_sensitive else query.casefold()
    next_cursor = None
    for index, record in enumerate(files[:40]):
        if scanned and (monotonic() >= deadline or scanned_bytes + record.size_bytes > 2 * 1024 * 1024):
            next_cursor = (file_index + index) * 1000000
            break
        scanned += 1
        try:
            source = verified_content(project, record)
        except SourceUnavailable:
            withheld += 1
            continue
        scanned_bytes += record.size_bytes
        for number, line in enumerate(source.splitlines(), 1):
            if index == 0 and number <= line_offset:
                continue
            haystack = line if case_sensitive else line.casefold()
            position = haystack.find(needle)
            if position >= 0:
                if not case_sensitive and len(haystack) != len(line):
                    folded_offset = 0
                    for original_offset, character in enumerate(line):
                        folded_offset += len(character.casefold())
                        if folded_offset > position:
                            position = original_offset
                            break
                items.append(
                    {
                        "path": record.path,
                        "line": number,
                        "excerpt": line[max(0, position - 80) : position + 240],
                        "sha256": record.sha256,
                    }
                )
                if len(items) == limit:
                    next_cursor = (file_index + index) * 1000000 + number
                    break
        if next_cursor is not None:
            break
    else:
        if len(files) > 40:
            next_cursor = (file_index + 40) * 1000000
    return {
        "items": items,
        "next_cursor": next_cursor,
        "total": None,
        "scanned_files": scanned,
        "scanned_bytes": scanned_bytes,
        "unavailable_files": withheld,
        "semantics": (
            "Literal match over verified source only; result count is this bounded page, not repository total."
        ),
        "limits": {"files": 40, "bytes": 2 * 1024 * 1024, "cooperative_seconds": 1},
    }
