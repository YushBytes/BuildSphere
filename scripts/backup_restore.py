"""
BuildSphere backup, restore and verification (Phase 12). See docs/operations/BACKUP_AND_DISASTER_RECOVERY.md.

    python scripts/backup_restore.py backup  --out /backups/2026-12-06T0200
    python scripts/backup_restore.py verify-backup --backup /backups/2026-12-06T0200
    python scripts/backup_restore.py restore --backup /backups/2026-12-06T0200 --database-url <EMPTY database>
        --workspace-root <new dir>
    python scripts/backup_restore.py verify

DATABASE_URL and WORKSPACE_ROOT default to the environment. `restore` refuses a non-empty target database.
Output is JSON and never contains the database URL or any credential.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.platform.backup import BackupError, backup, load_manifest, pg_connection, restore, verify  # noqa: E402


def _tool(name: str) -> str:
    """pg_dump/pg_restore, from PG_BIN_DIR when set (use client tools of the SAME major version as the server)."""
    bin_dir = os.environ.get("PG_BIN_DIR", "").strip()
    return str(Path(bin_dir) / name) if bin_dir else name


def _client_major(name: str) -> int:
    out = subprocess.run([_tool(name), "--version"], capture_output=True, text=True, timeout=30, check=False).stdout
    match = re.search(r"(\d+)(?:\.\d+)?", out)
    if not match:
        raise BackupError(f"Could not determine the {name} version.")
    return int(match.group(1))


def _server_major(database_url: str) -> int:
    from sqlalchemy import create_engine, text

    engine = create_engine(database_url)
    try:
        with engine.connect() as conn:
            return int(conn.execute(text("SHOW server_version_num")).scalar_one()) // 10000
    finally:
        engine.dispose()


def _check_versions(name: str, database_url: str) -> None:
    """A dump made by newer client tools may not restore into an older server (e.g. pg_dump 17 writes
    `SET transaction_timeout`, unknown to PostgreSQL 16). Refuse instead of producing an unrestorable backup."""
    client, server = _client_major(name), _server_major(database_url)
    if client > server:
        raise BackupError(
            f"{name} {client} is newer than the PostgreSQL {server} server; set PG_BIN_DIR to the "
            f"PostgreSQL {server} client tools (for example /usr/lib/postgresql/{server}/bin)."
        )


def pg_dump(database_url: str, out: Path) -> None:
    _check_versions("pg_dump", database_url)
    args, env = pg_connection(database_url)
    result = subprocess.run(
        [_tool("pg_dump"), "-Fc", "--no-owner", "--no-privileges", "-f", str(out), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
    )
    if result.returncode != 0:
        raise BackupError(f"pg_dump failed: {result.stderr.strip()[:300]}")


def pg_restore(database_url: str, dump: Path) -> None:
    _check_versions("pg_restore", database_url)
    args, env = pg_connection(database_url)
    result = subprocess.run(
        [_tool("pg_restore"), "--no-owner", "--no-privileges", "--exit-on-error", *args, str(dump)],
        env=env,
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
    )
    if result.returncode != 0:
        raise BackupError(f"pg_restore failed: {result.stderr.strip()[:300]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore", "verify", "verify-backup"):
        p = sub.add_parser(name)
        p.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
        p.add_argument("--workspace-root", default=os.environ.get("WORKSPACE_ROOT", str(ROOT / "outputs")))
        if name == "backup":
            p.add_argument("--out", required=True)
        if name in ("restore", "verify-backup"):
            p.add_argument("--backup", required=True)
        if name == "restore":
            p.add_argument(
                "--record-in",
                action="append",
                default=[],
                help="Also record the restore-test outcome in this (production) workspace root.",
            )
    args = parser.parse_args()
    try:
        if args.command == "backup":
            m = backup(args.database_url, Path(args.workspace_root), Path(args.out), pg_dump=pg_dump)
            result = {
                "ok": True,
                "tables": len(m["table_counts"]),
                "artifacts": len(m["artifacts"]),
                "alembic_revision": m["alembic_revision"],
            }
        elif args.command == "verify-backup":
            m = load_manifest(Path(args.backup))
            result = {"ok": True, "created_at": m["created_at"], "artifacts": len(m["artifacts"])}
        elif args.command == "restore":
            result = restore(
                Path(args.backup),
                args.database_url,
                Path(args.workspace_root),
                alembic_ini=ROOT / "alembic.ini",
                record_in=tuple(args.record_in),
                pg_restore=pg_restore,
            )
        else:
            result = verify(args.database_url, Path(args.workspace_root))
    except BackupError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
