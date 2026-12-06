"""
Backup and restore (Phase 12) against DISPOSABLE databases created for this test: an Alembic-migrated source with
real platform data, artifacts, workflow state, audit history and usage records is backed up and restored into a new,
empty database and workspace, then verified (hashes, referential integrity, workflow consistency, row counts).
PostgreSQL is covered when BUILDSPHERE_TEST_DATABASE_URL points at a disposable PostgreSQL server and pg_dump exists.
"""

import os
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from src import config as config_module
from src.platform.backup import BackupError, backup, load_manifest, restore, verify

ROOT_FOR_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"

ROOT = Path(__file__).resolve().parents[2]


def _migrate(url: str, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    config_module.get_settings.cache_clear()
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def _seed(url: str, workspace: Path, monkeypatch) -> dict:
    """Real rows through the real services: users, an organization, a project, artifacts, a run, audit and usage."""
    monkeypatch.setenv("WORKSPACE_ROOT", str(workspace))
    config_module.get_settings.cache_clear()
    from src.boom.engine.models import Task, WorkflowRun
    from src.platform.artifacts import service as artifacts
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations as orgs
    from src.platform.repositories import projects as projects_repo
    from src.platform.repositories import users as users_repo
    from src.platform.services import audit
    from src.platform.usage.models import UsageLedgerEntry

    engine = create_engine(url)
    with Session(engine) as db:
        u = users_repo.create(db, email=f"ops-{uuid.uuid4().hex[:6]}@example.com", name="Ops")
        org = orgs.create(db, name="Backup Org", slug=f"backup-{uuid.uuid4().hex[:6]}")
        orgs.add_member(db, organization_id=org.id, user_id=u.id, role=MembershipRole.OWNER)
        p = projects_repo.create(db, organization_id=org.id, name="Backup", slug="backup", description=None)
        db.flush()
        a1 = artifacts.register(
            db,
            organization_id=org.id,
            project_id=p.id,
            artifact_type="report",
            name="a.json",
            data=b'{"report": 1}',
            media_type="application/json",
            created_by=u.id,
        )
        artifacts.register(
            db,
            organization_id=org.id,
            project_id=p.id,
            artifact_type="report",
            name="b.bin",
            data=os.urandom(4096),
            media_type="application/octet-stream",
            created_by=u.id,
        )
        run = WorkflowRun(
            organization_id=org.id,
            project_id=p.id,
            workflow_type="engineering_plan",
            workflow_version=1,
            status="completed",
            input={},
            completed_at=datetime.now(UTC),
            created_by=u.id,
        )
        db.add(run)
        db.flush()
        db.add(
            Task(
                run_id=run.id,
                project_id=p.id,
                key="plan",
                task_type="engineering_plan.build",
                task_version=1,
                status="succeeded",
                input={},
                max_attempts=1,
                attempt_budget=1,
                attempt_timeout_seconds=60,
                total_timeout_seconds=600,
                completed_at=datetime.now(UTC),
            )
        )
        audit.record(
            db, action="test.seeded", resource_type="project", resource_id=p.id, organization_id=org.id, user_id=u.id
        )
        db.add(
            UsageLedgerEntry(
                organization_id=org.id,
                project_id=p.id,
                provider="gemini",
                model="m",
                status="settled",
                reserved_input_tokens=1,
                reserved_output_tokens=1,
                input_tokens=3,
                output_tokens=4,
                started_at=datetime.now(UTC),
            )
        )
        db.commit()
        result = {"artifact_sha": a1.sha256, "project": p.id, "org": org.id}
    engine.dispose()
    return result


def _pg_tools() -> dict:
    import importlib.util

    spec = importlib.util.spec_from_file_location("backup_restore_cli", ROOT_FOR_SCRIPTS / "backup_restore.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {"pg_dump": module.pg_dump, "pg_restore": module.pg_restore}


def _roundtrip(src_url: str, dst_url: str, tmp_path: Path, monkeypatch) -> None:
    src_ws, dst_ws, out = tmp_path / "src-ws", tmp_path / "dst-ws", tmp_path / "backup"
    src_ws.mkdir()
    dst_ws.mkdir()
    _migrate(src_url, monkeypatch)
    seeded = _seed(src_url, src_ws, monkeypatch)
    tools = _pg_tools() if src_url.startswith("postgresql") else {}
    manifest = backup(src_url, src_ws, out, pg_dump=tools.get("pg_dump"))
    assert manifest["alembic_revision"] and len(manifest["artifacts"]) == 2
    assert (
        "postgresql://" not in (out / "manifest.json").read_text()
        and "sqlite:" not in (out / "manifest.json").read_text()
    )
    report = restore(out, dst_url, dst_ws, alembic_ini=ROOT / "alembic.ini", pg_restore=tools.get("pg_restore"))
    assert report["ok"], report
    assert report["checks"]["artifacts_verified"] == 2 and report["checks"]["row_count_mismatches"] == {}
    assert report["checks"]["orphan_tasks"] == 0 and report["checks"]["terminal_runs_without_completion"] == 0
    restored = verify(dst_url, dst_ws)
    assert restored["ok"] and restored["checks"]["alembic_revision"] == manifest["alembic_revision"]
    engine = create_engine(dst_url)
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT COUNT(*) FROM platform_audit_logs WHERE action = 'test.seeded'")).scalar_one()
            == 1
        )
        assert conn.execute(text("SELECT COUNT(*) FROM usage_ledger")).scalar_one() == 1
        assert (
            conn.execute(text("SELECT sha256 FROM artifacts WHERE name = 'a.json'")).scalar_one()
            == seeded["artifact_sha"]
        )
    engine.dispose()
    # A second restore into the now non-empty target is refused (never overwrite a live database).
    with pytest.raises(BackupError, match="not empty"):
        restore(out, dst_url, dst_ws, alembic_ini=ROOT / "alembic.ini")


def test_sqlite_backup_restore_roundtrip(tmp_path, monkeypatch):
    _roundtrip(f"sqlite:///{tmp_path / 'source.db'}", f"sqlite:///{tmp_path / 'restored.db'}", tmp_path, monkeypatch)
    config_module.get_settings.cache_clear()


def test_tampered_or_incomplete_backups_are_refused_before_anything_is_written(tmp_path, monkeypatch):
    src = f"sqlite:///{tmp_path / 'source.db'}"
    ws = tmp_path / "ws"
    ws.mkdir()
    _migrate(src, monkeypatch)
    _seed(src, ws, monkeypatch)
    out = tmp_path / "backup"
    manifest = backup(src, ws, out)
    first = out / manifest["artifacts"][0]["path"]
    original = first.read_bytes()
    first.write_bytes(original + b"x")
    with pytest.raises(BackupError, match="does not match"):
        load_manifest(out)
    target = tmp_path / "never-created.db"
    with pytest.raises(BackupError):
        restore(out, f"sqlite:///{target}", tmp_path / "dst", alembic_ini=ROOT / "alembic.ini")
    assert not target.exists()
    first.write_bytes(original)
    (out / "manifest.json").write_text((out / "manifest.json").read_text().replace('"dialect"', '"dialect" '))
    with pytest.raises(BackupError, match="checksum"):
        load_manifest(out)
    # A backup directory that is not empty is never overwritten.
    with pytest.raises(BackupError, match="not empty"):
        backup(src, ws, out)
    config_module.get_settings.cache_clear()


def test_a_missing_artifact_blob_fails_verification(tmp_path, monkeypatch):
    src = f"sqlite:///{tmp_path / 'source.db'}"
    ws = tmp_path / "ws"
    ws.mkdir()
    _migrate(src, monkeypatch)
    _seed(src, ws, monkeypatch)
    blob = next(p for p in ws.rglob("*") if p.is_file() and "artifacts" in p.parts)
    blob.unlink()
    report = verify(src, ws)
    assert not report["ok"] and "artifact" in report["problems"][0]
    with pytest.raises(BackupError, match="missing"):
        backup(src, ws, tmp_path / "b2")
    config_module.get_settings.cache_clear()


PG = os.environ.get("BUILDSPHERE_TEST_DATABASE_URL", "")


@pytest.mark.skipif(
    not PG.startswith("postgresql") or shutil.which("pg_dump") is None,
    reason="needs a disposable PostgreSQL server (BUILDSPHERE_TEST_DATABASE_URL) and pg_dump",
)
def test_postgresql_backup_restore_roundtrip(tmp_path, monkeypatch):
    admin = create_engine(PG, isolation_level="AUTOCOMMIT")
    suffix = uuid.uuid4().hex[:8]
    names = (f"bs_backup_src_{suffix}", f"bs_backup_dst_{suffix}")
    with admin.connect() as conn:
        for n in names:
            conn.execute(text(f'CREATE DATABASE "{n}"'))
    base = PG.rsplit("/", 1)[0]
    try:
        _roundtrip(f"{base}/{names[0]}", f"{base}/{names[1]}", tmp_path, monkeypatch)
    finally:
        config_module.get_settings.cache_clear()
        with admin.connect() as conn:
            for n in names:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)'))
        admin.dispose()
