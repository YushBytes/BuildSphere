"""
Disposable-database strategy for platform tests: every test gets a freshly
recreated SQLite schema (DATABASE_URL is set to a temp sqlite file in the
root tests/conftest.py). This is deliberately NOT the production database —
see tests/platform/test_postgres_integration.py for the real-Postgres
tests, which are skipped when Postgres isn't reachable.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.platform.database import Base, get_engine, get_session_factory
from src.platform.models import MembershipRole, User
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.repositories import users as users_repo

# Importing this registers Boom's tables (boom_runs/boom_stages/boom_events)
# onto the same Base.metadata the `db` fixture below creates — needed even
# for test files that never import src.boom themselves, since pytest
# collects (imports) every test module before any test runs.
import src.boom.models  # noqa: F401
import src.intelligence.models  # noqa: F401 — Intelligence tables, same Base/metadata
import src.boom.engine.models  # noqa: F401 — Boom task engine tables (Phase 3)
import src.platform.usage.models  # noqa: F401 — usage ledger and budgets (Phase 3)
import src.platform.artifacts.models  # noqa: F401 — artifact registry (Phase 3)
import src.agents.models  # noqa: F401 — Agent Runtime (Phase 4)
import src.project_intel.models  # noqa: F401 — Project Intelligence (Phase 5)
import src.sandbox.models  # noqa: F401 — Assembly Sandbox (Phase 6)
import src.quality.models  # noqa: F401 — Quality Guardian (Phase 7)
import src.recovery.models  # noqa: F401 — Recovery Engine (Phase 8)
import src.delivery.models  # noqa: F401 — Delivery Platform (Phase 9)
import src.platform.auth.models  # noqa: F401 — authentication and sessions (Phase 12)
import src.platform.ratelimit  # noqa: F401 — rate-limit windows (Phase 12)
import src.platform.secrets.models  # noqa: F401 — platform secret metadata (Phase 12)
import src.platform.health  # noqa: F401 — worker heartbeats (Phase 12)
import src.bench.models  # noqa: F401 — BuildSphere Bench (Phase 12)


@pytest.fixture()
def db() -> Session:
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def user(db: Session) -> User:
    u = users_repo.create(db, email="alice@example.com", name="Alice")
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def other_user(db: Session) -> User:
    u = users_repo.create(db, email="mallory@example.com", name="Mallory")
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def organization(db: Session, user: User):
    org = organizations_repo.create(db, name="Acme Inc", slug="acme-inc")
    organizations_repo.add_member(db, organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER)
    db.commit()
    db.refresh(org)
    return org


@pytest.fixture()
def project(db: Session, organization):
    p = projects_repo.create(
        db, organization_id=organization.id, name="Test Project", slug="test-project", description=None,
    )
    db.commit()
    db.refresh(p)
    return p


@pytest.fixture()
def client(db):
    """
    A TestClient for the full app (AI endpoints + platform endpoints),
    sharing the same disposable SQLite database as the `db` fixture.
    """
    import api
    return TestClient(api.app)
