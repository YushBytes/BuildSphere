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
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.platform.backup import BackupError, backup, load_manifest, pg_connection, restore, verify  # noqa: E402


def pg_dump(database_url: str, out: Path) -> None:
    args, env = pg_connection(database_url)
    result = subprocess.run(
        ["pg_dump", "-Fc", "--no-owner", "--no-privileges", "-f", str(out), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
    )
    if result.returncode != 0:
        raise BackupError(f"pg_dump failed: {result.stderr.strip()[:300]}")


def pg_restore(database_url: str, dump: Path) -> None:
    args, env = pg_connection(database_url)
    result = subprocess.run(
        ["pg_restore", "--no-owner", "--no-privileges", "--exit-on-error", *args, str(dump)],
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
