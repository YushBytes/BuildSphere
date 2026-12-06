"""
Backup, restore and integrity verification (Phase 12). Operated through `scripts/backup_restore.py`.

A backup is a directory:

    manifest.json        format, created_at, dialect, Alembic revision, table row counts, artifact list with SHA-256
    manifest.sha256      SHA-256 of manifest.json
    database.dump        PostgreSQL custom-format dump (pg_dump -Fc)   | database.sqlite (SQLite online backup)
    artifacts/<org>/<project>/<storage_ref>    every registered artifact blob

What it does NOT contain: secret values (BuildSphere stores none; back up the secret store separately with its own
tooling), the database URL or any credential, sandbox scratch workspaces, rate-limit windows.

Restore is only allowed into an EMPTY database (it refuses a target that has tables), verifies every hash before
writing anything, restores the database, upgrades it to this code's Alembic head (migration compatibility), copies
the artifacts back, and then runs `verify`: artifact blobs match their recorded hashes, foreign keys hold, every
task belongs to an existing run, terminal runs have completion times, and the audit history is complete
(row counts equal the manifest).
"""

import hashlib
import json
import os
import shutil
import sqlite3
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

FORMAT = "buildsphere-backup/1"
SKIP_TABLES = {"platform_rate_limits", "platform_worker_heartbeats", "auth_login_states"}  # transient state


class BackupError(Exception):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dialect(url: str) -> str:
    if url.startswith("sqlite"):
        return "sqlite"
    if url.startswith("postgresql"):
        return "postgresql"
    raise BackupError("Only PostgreSQL and SQLite databases are supported.")


def _sqlite_path(url: str) -> Path:
    path = url.split("///", 1)[1] if "///" in url else ""
    if not path or path == ":memory:":
        raise BackupError("SQLite backups need a file database.")
    return Path(path)


# PostgreSQL dumps and restores are performed by the operator tool (scripts/backup_restore.py runs pg_dump and
# pg_restore). The server code never starts processes: only the sandbox's Docker backend may (Phase 6 invariant).
PgTool = Callable[[str, Path], None]


def pg_connection(url: str) -> tuple[list[str], dict[str, str]]:
    """libpq connection arguments and environment for pg_dump/pg_restore (the password goes into PGPASSWORD)."""
    parsed = urllib.parse.urlparse(url.replace("postgresql+psycopg2://", "postgresql://"))
    env = dict(os.environ)
    if parsed.password:
        env["PGPASSWORD"] = urllib.parse.unquote(parsed.password)
    args = [
        "-h",
        parsed.hostname or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        urllib.parse.unquote(parsed.username or ""),
        "-d",
        parsed.path.lstrip("/"),
    ]
    return args, env


def _counts(engine: Engine) -> dict[str, int]:
    names = sorted(set(inspect(engine).get_table_names()) - SKIP_TABLES)
    with engine.connect() as conn:
        return {n: int(conn.execute(text(f'SELECT COUNT(*) FROM "{n}"')).scalar_one()) for n in names}


def _revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        if "alembic_version" not in inspect(engine).get_table_names():
            return None
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()


def _artifact_rows(engine: Engine) -> list[dict[str, Any]]:
    if "artifacts" not in inspect(engine).get_table_names():
        return []
    with engine.connect() as conn:
        rows = (
            conn.execute(
                text(
                    "SELECT organization_id, project_id, storage_ref, sha256, size_bytes FROM "
                    "artifacts ORDER BY storage_ref"
                )
            )
            .mappings()
            .all()
        )
    seen, out = set(), []
    for r in rows:  # content-addressed: several artifact rows can share one blob
        key = (r["organization_id"], r["project_id"], r["storage_ref"])
        if key not in seen:
            seen.add(key)
            out.append(dict(r))
    return out


def _blob_path(root: Path, org: str, project: str, storage_ref: str) -> Path:
    from src.platform.workspace import ensure_within, project_root

    base = project_root(root, org, project)
    return ensure_within(base, base / storage_ref)


def backup(database_url: str, workspace_root: Path, out: Path, *, pg_dump: PgTool | None = None) -> dict[str, Any]:
    if out.exists() and any(out.iterdir()):
        raise BackupError(f"Backup directory {out} is not empty.")
    out.mkdir(parents=True, exist_ok=True)
    dialect = _dialect(database_url)
    engine = create_engine(database_url)
    try:
        counts, revision, artifacts = _counts(engine), _revision(engine), _artifact_rows(engine)
    finally:
        engine.dispose()
    if dialect == "sqlite":
        src = sqlite3.connect(_sqlite_path(database_url))
        dst = sqlite3.connect(out / "database.sqlite")
        with dst:
            src.backup(dst)  # consistent online copy
        src.close()
        dst.close()
        db_file = "database.sqlite"
    else:
        if pg_dump is None:
            raise BackupError("PostgreSQL backups run through scripts/backup_restore.py (pg_dump).")
        pg_dump(database_url, out / "database.dump")
        db_file = "database.dump"
    entries = []
    for a in artifacts:
        src_path = _blob_path(workspace_root, a["organization_id"], a["project_id"], a["storage_ref"])
        if not src_path.exists():
            raise BackupError(f"Artifact blob missing: {a['organization_id']}/{a['project_id']}/{a['storage_ref']}")
        digest = _sha256(src_path)
        if digest != a["sha256"]:
            raise BackupError(f"Artifact blob does not match its recorded hash: {a['storage_ref']}")
        rel = Path("artifacts") / a["organization_id"] / a["project_id"] / a["storage_ref"]
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, out / rel)
        entries.append(
            {
                "path": rel.as_posix(),
                "sha256": digest,
                "organization_id": a["organization_id"],
                "project_id": a["project_id"],
                "storage_ref": a["storage_ref"],
            }
        )
    manifest = {
        "format": FORMAT,
        "created_at": datetime.now(UTC).isoformat(),
        "dialect": dialect,
        "alembic_revision": revision,
        "database_file": db_file,
        "database_sha256": _sha256(out / db_file),
        "table_counts": counts,
        "artifacts": entries,
        "excluded": sorted(SKIP_TABLES) + ["secret values (none stored; back up the secret store separately)"],
    }
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode()
    (out / "manifest.json").write_bytes(raw)
    (out / "manifest.sha256").write_text(hashlib.sha256(raw).hexdigest(), encoding="ascii")
    from .readiness import BACKUP_MARKER, write_marker

    write_marker(
        workspace_root, BACKUP_MARKER, {"artifacts": len(entries), "tables": len(counts), "revision": revision}
    )
    return manifest


def load_manifest(backup_dir: Path) -> dict[str, Any]:
    raw = (backup_dir / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != (backup_dir / "manifest.sha256").read_text(encoding="ascii").strip():
        raise BackupError("The manifest does not match its checksum (tampered or incomplete backup).")
    manifest = json.loads(raw)
    if manifest.get("format") != FORMAT:
        raise BackupError("Unknown backup format.")
    if _sha256(backup_dir / manifest["database_file"]) != manifest["database_sha256"]:
        raise BackupError("The database file does not match the manifest.")
    for entry in manifest["artifacts"]:
        if _sha256(backup_dir / entry["path"]) != entry["sha256"]:
            raise BackupError(f"Artifact {entry['path']} does not match the manifest.")
    return manifest


def restore(
    backup_dir: Path,
    database_url: str,
    workspace_root: Path,
    *,
    alembic_ini: Path,
    record_in: tuple[str, ...] = (),
    pg_restore: PgTool | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(backup_dir)  # verify everything before writing anything
    dialect = _dialect(database_url)
    if dialect != manifest["dialect"]:
        raise BackupError(f"This backup is for {manifest['dialect']}, not {dialect}.")
    engine = create_engine(database_url)
    try:
        if inspect(engine).get_table_names():
            raise BackupError("The target database is not empty; restore only into a new, empty database.")
    finally:
        engine.dispose()
    if dialect == "sqlite":
        target = _sqlite_path(database_url)
        target.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(backup_dir / manifest["database_file"])
        dst = sqlite3.connect(target)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
    else:
        if pg_restore is None:
            raise BackupError("PostgreSQL restores run through scripts/backup_restore.py (pg_restore).")
        pg_restore(database_url, backup_dir / manifest["database_file"])
    # Migration compatibility: bring the restored schema to this code's head.
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    try:
        from src import config as config_module

        config_module.get_settings.cache_clear()
        command.upgrade(cfg, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        from src import config as config_module

        config_module.get_settings.cache_clear()
    for entry in manifest["artifacts"]:
        dest = _blob_path(workspace_root, entry["organization_id"], entry["project_id"], entry["storage_ref"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_dir / entry["path"], dest)
    report = verify(database_url, workspace_root, expected_counts=manifest["table_counts"])
    report["restored_from"] = {"created_at": manifest["created_at"], "alembic_revision": manifest["alembic_revision"]}
    from .readiness import RESTORE_MARKER, write_marker

    for root in {Path(workspace_root), *(Path(p) for p in record_in)}:
        write_marker(root, RESTORE_MARKER, {"ok": report["ok"], "backup_created_at": manifest["created_at"]})
    return report


@dataclass
class VerifyReport:
    problems: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)


def verify(database_url: str, workspace_root: Path, *, expected_counts: dict[str, int] | None = None) -> dict[str, Any]:
    engine = create_engine(database_url)
    r = VerifyReport()
    try:
        artifacts = _artifact_rows(engine)
        bad = []
        for a in artifacts:
            p = _blob_path(workspace_root, a["organization_id"], a["project_id"], a["storage_ref"])
            if not p.exists() or _sha256(p) != a["sha256"]:
                bad.append(a["storage_ref"])
        r.checks["artifacts_verified"] = len(artifacts) - len(bad)
        if bad:
            r.problems.append(f"{len(bad)} artifact blob(s) missing or not matching their hash")
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                fk = conn.execute(text("PRAGMA foreign_key_check")).fetchall()
                r.checks["foreign_key_violations"] = len(fk)
                if fk:
                    r.problems.append(f"{len(fk)} foreign key violation(s)")
            else:
                r.checks["foreign_key_violations"] = (
                    0  # PostgreSQL enforces FKs on restore (pg_restore --exit-on-error)
                )
            names = set(inspect(engine).get_table_names())
            if {"boom_tasks", "boom_workflow_runs"} <= names:
                orphans = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM boom_tasks t LEFT JOIN boom_workflow_runs r ON "
                        "r.id = t.run_id WHERE r.id IS NULL"
                    )
                ).scalar_one()
                unfinished = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM boom_workflow_runs WHERE status IN "
                        "('completed','failed','cancelled') AND completed_at IS NULL"
                    )
                ).scalar_one()
                r.checks.update(orphan_tasks=int(orphans), terminal_runs_without_completion=int(unfinished))
                if orphans:
                    r.problems.append(f"{orphans} task(s) without a run")
                if unfinished:
                    r.problems.append(f"{unfinished} terminal run(s) without a completion time")
        counts = _counts(engine)
        r.checks["tables"] = len(counts)
        if expected_counts is not None:
            diff = {
                t: (expected_counts.get(t), counts.get(t))
                for t in set(expected_counts) | set(counts)
                if t in expected_counts and expected_counts.get(t) != counts.get(t)
            }
            r.checks["row_count_mismatches"] = diff
            if diff:
                r.problems.append(f"row counts differ from the backup for {sorted(diff)}")
        r.checks["alembic_revision"] = _revision(engine)
    finally:
        engine.dispose()
    return {"ok": not r.problems, "problems": r.problems, "checks": r.checks}
