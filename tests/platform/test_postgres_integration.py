"""
Real-PostgreSQL integration tests.

Every other test in tests/platform/ runs against a disposable SQLite
database (see tests/platform/conftest.py) — deliberately fast and
dependency-free, but NOT proof that this schema behaves identically on
the platform's actual production database engine (Postgres-specific
behavior: native ENUM types, JSONB semantics, real concurrent-connection
locking, etc).

This file is the real thing. It is skipped automatically unless a
reachable Postgres is configured via TEST_DATABASE_URL, so it never
silently "passes" without actually running.

To run these for real:

    docker run -d --name launchpad-pg -e POSTGRES_PASSWORD=postgres \\
        -e POSTGRES_DB=launchpad_test -p 5432:5432 postgres:16

    export TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/launchpad_test
    pytest tests/platform/test_postgres_integration.py -v

(On Windows/PowerShell: $env:TEST_DATABASE_URL = "...", then pytest ...)

As of this Phase 1 implementation, neither Docker nor a local PostgreSQL
server is available in the development environment these tests were
written in, so this file has only been verified to *collect* correctly
and *skip* correctly — it has not been run against a live Postgres here.
"""
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.platform.models import Base, MembershipRole, Organization, OrganizationMembership, User

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="TEST_DATABASE_URL not set — real-Postgres integration tests are blocked in this environment. "
           "See this file's module docstring for exact setup commands.",
)


@pytest.fixture()
def pg_session():
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_schema_creates_cleanly_on_postgres(pg_session):
    org = Organization(name="Acme", slug="acme")
    pg_session.add(org)
    pg_session.commit()
    assert org.id is not None


def test_native_enum_round_trips_on_postgres(pg_session):
    org = Organization(name="Acme", slug="acme")
    user = User(email="a@example.com", name="A")
    pg_session.add_all([org, user])
    pg_session.commit()

    membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=MembershipRole.OWNER)
    pg_session.add(membership)
    pg_session.commit()
    pg_session.refresh(membership)

    assert membership.role == MembershipRole.OWNER
