"""
The ORM must work against a schema built by ALEMBIC — the documented way
to create a real database — not only against Base.metadata.create_all(),
which every other platform test uses.

Regression: models persisted enum NAMES ("ACTIVE") while the migration
created PostgreSQL enum types with enum VALUES ("active"), so every insert
into an enum column failed on a migrated Postgres database. SQLite doesn't
enforce enum types, so the raw stored value is asserted as well.

Runs on a temporary SQLite file, and additionally on PostgreSQL when
TEST_DATABASE_URL (a DISPOSABLE database) is set.
"""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from src.platform.models import (
    Base, Credential, CredentialType, Job, JobStatus, MembershipRole, Organization,
    OrganizationMembership, Plugin, PluginStatus, Project, ProjectPlugin, ProjectStatus, User, UserStatus,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

TARGETS = ["sqlite"] + (["postgresql"] if os.environ.get("TEST_DATABASE_URL") else [])


def _alembic_config() -> Config:
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    return cfg


@pytest.fixture(params=TARGETS)
def migrated_engine(request, tmp_path, monkeypatch):
    from src import config as config_module

    url = f"sqlite:///{tmp_path / 'migrated.db'}" if request.param == "sqlite" else os.environ["TEST_DATABASE_URL"]
    engine = create_engine(url)
    if request.param == "sqlite":
        # Same as the application's engine (src/platform/database/session.py): enforce foreign keys.
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

    if request.param == "postgresql":
        # Shared disposable DB: clear anything left by create_all()-based tests.
        Base.metadata.drop_all(engine)
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))

    # migrations/env.py takes the URL from settings.database_url.
    monkeypatch.setenv("DATABASE_URL", url)
    config_module.get_settings.cache_clear()
    cfg = _alembic_config()
    try:
        command.upgrade(cfg, "head")
        yield engine
    finally:
        engine.dispose()
        command.downgrade(cfg, "base")
        monkeypatch.undo()
        config_module.get_settings.cache_clear()


ENUM_COLUMNS = [
    ("platform_users", "status", "active"),
    ("platform_organization_memberships", "role", "owner"),
    ("platform_projects", "status", "draft"),
    ("platform_plugins", "status", "active"),
    ("platform_project_plugins", "status", "enabled"),
    ("platform_credentials", "credential_type", "api_key"),
    ("platform_jobs", "status", "queued"),
]


def test_orm_round_trips_every_enum_column_on_migrated_schema(migrated_engine):
    assert "platform_users" in inspect(migrated_engine).get_table_names()
    session = sessionmaker(bind=migrated_engine)()
    try:
        user = User(email="a@example.com", name="A", status=UserStatus.ACTIVE)
        org = Organization(name="Acme", slug="acme")
        session.add_all([user, org])
        session.flush()
        project = Project(organization_id=org.id, name="Site", slug="site", status=ProjectStatus.DRAFT)
        plugin = Plugin(slug="booking", name="Booking", status=PluginStatus.ACTIVE, manifest={})
        session.add_all([
            OrganizationMembership(organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER),
            project, plugin,
        ])
        session.flush()
        session.add_all([
            ProjectPlugin(project_id=project.id, plugin_id=plugin.id, version="1.0.0", configuration={}),
            Credential(organization_id=org.id, provider="stripe", credential_type=CredentialType.API_KEY, metadata_={}),
            Job(project_id=project.id, type="noop", status=JobStatus.QUEUED, input={}),
        ])
        session.commit()

        with migrated_engine.connect() as conn:
            for table, column, expected in ENUM_COLUMNS:
                stored = conn.execute(text(f"SELECT {column} FROM {table}")).scalar_one()
                assert stored == expected, f"{table}.{column} stored {stored!r}, migration expects {expected!r}"

        session.expire_all()
        assert session.get(User, user.id).status is UserStatus.ACTIVE
        assert session.get(Project, project.id).status is ProjectStatus.DRAFT
    finally:
        session.close()


def test_boom_enum_columns_round_trip_on_migrated_schema(migrated_engine):
    from src.boom.models import BoomEvent, BoomRun, BoomStage
    from src.boom.models.enums import BoomRunStatus, StageName, StageStatus

    session = sessionmaker(bind=migrated_engine)()
    try:
        org = Organization(name="Acme", slug="acme")
        session.add(org)
        session.flush()
        project = Project(organization_id=org.id, name="Site", slug="site")
        session.add(project)
        session.flush()
        job = Job(project_id=project.id, type="boom_run", input={})
        session.add(job)
        session.flush()
        run = BoomRun(project_id=project.id, job_id=job.id, status=BoomRunStatus.PENDING, input={})
        session.add(run)
        session.flush()
        session.add(BoomStage(run_id=run.id, name=StageName.INTENT, sequence=0, status=StageStatus.PENDING, input={}))
        session.add(BoomEvent(run_id=run.id, event_type="RUN_CREATED", payload={}))
        session.commit()

        with migrated_engine.connect() as conn:
            assert conn.execute(text("SELECT status FROM boom_runs")).scalar_one() == "pending"
            assert conn.execute(text("SELECT name FROM boom_stages")).scalar_one() == "intent"
            assert conn.execute(text("SELECT status FROM boom_stages")).scalar_one() == "pending"

        session.expire_all()
        assert session.get(BoomRun, run.id).status is BoomRunStatus.PENDING
    finally:
        session.close()


def test_intelligence_tables_round_trip_on_migrated_schema(migrated_engine):
    from src.intelligence.models import ClarificationQuestion, IdeaRevision, IntelligenceArtifact

    session = sessionmaker(bind=migrated_engine)()
    try:
        user = User(email="i@example.com", name="I")
        org = Organization(name="Acme", slug="acme")
        session.add_all([user, org])
        session.flush()
        project = Project(organization_id=org.id, name="Site", slug="site")
        session.add(project)
        session.flush()
        session.add(IdeaRevision(project_id=project.id, revision=1, content={"title": "T", "description": "D"},
                                 created_by=user.id))
        session.add(IntelligenceArtifact(project_id=project.id, kind="requirements", version=1, schema_version="1.0",
                                         idea_revision=1, based_on={"idea": 1}, content={"summary": "s"},
                                         content_sha256="0" * 64, generated_by="llm", meta={"provider": "fake"},
                                         created_by=user.id))
        question = ClarificationQuestion(project_id=project.id, key="Q-001", category="deployment", question="Where?",
                                         reason="r", priority="medium", blocks_architecture=True,
                                         related_requirement_ids=["FR-001"], source="rule", status="open")
        session.add(question)
        session.flush()
        from src.intelligence.repository import add_answer
        add_answer(session, question, answer="AWS", answered_by=user.id)
        session.commit()

        session.expire_all()
        q = session.query(ClarificationQuestion).one()
        assert q.latest_answer == "AWS" and q.related_requirement_ids == ["FR-001"] and q.blocks_architecture is True
        art = session.query(IntelligenceArtifact).one()
        assert art.based_on == {"idea": 1} and art.meta == {"provider": "fake"}

        # Version uniqueness is enforced by the database.
        session.add(IntelligenceArtifact(project_id=project.id, kind="requirements", version=1, schema_version="1.0",
                                         idea_revision=1, based_on={}, content={}, content_sha256="1" * 64,
                                         generated_by="llm", meta={}))
        import sqlalchemy.exc
        with pytest.raises(sqlalchemy.exc.IntegrityError):
            session.commit()
        session.rollback()

        # Deleting the project cascades to all Intelligence rows.
        session.delete(session.get(Project, project.id))
        session.commit()
        assert session.query(IntelligenceArtifact).count() == 0 and session.query(ClarificationQuestion).count() == 0
    finally:
        session.close()
