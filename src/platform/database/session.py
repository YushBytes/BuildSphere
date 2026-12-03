"""
Engine / session-factory / FastAPI dependency for the platform database.

Kept lazy and cached (not created at import time) so importing this module
never fails just because DATABASE_URL isn't configured — only code paths
that actually touch the platform database need it, and the existing
AI/ML endpoints from Phase 0 must keep working without a database at all.
"""
from functools import lru_cache
from typing import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from src.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Platform endpoints require a "
            "PostgreSQL connection string, e.g. "
            "postgresql+psycopg2://user:password@localhost:5432/buildsphere"
        )

    is_sqlite = settings.database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}

    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if is_sqlite:
        # SQLite is only used for local experimentation and the disposable
        # test database (see tests/platform/conftest.py) — production is
        # Postgres, which always enforces foreign keys. SQLite doesn't,
        # unless told to per-connection, so tests would silently lose that
        # integrity guarantee without this.
        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yields a request-scoped session, always closed after."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
