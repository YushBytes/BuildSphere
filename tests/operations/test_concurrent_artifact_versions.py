"""
Concurrent registrations of the same artifact name (Phase 12 regression). The performance smoke on PostgreSQL found
parallel identical repository imports failing with ArtifactConflict: both computed the same next version. A
registration that loses the race now takes the next free version instead of failing the task.
"""

from sqlalchemy import event, select

from src.platform.artifacts import service as artifacts
from src.platform.artifacts.models import Artifact
from src.platform.database import get_session_factory
from tests.platform.conftest import db, organization, project, user  # noqa: F401


def test_a_lost_version_race_takes_the_next_version(db, project):  # noqa: F811
    competitor_done = {"value": False}

    def compete(session, flush_context, instances):
        # Just before our insert, another worker commits version 1 of the same name.
        if competitor_done["value"] or not any(isinstance(o, Artifact) for o in session.new):
            return
        competitor_done["value"] = True
        other = get_session_factory()()
        try:
            artifacts.register(
                other,
                organization_id=project.organization_id,
                project_id=project.id,
                artifact_type="report",
                name="race.json",
                data=b"other",
                media_type="application/json",
            )
            other.commit()
        finally:
            other.close()

    event.listen(db, "before_flush", compete)
    try:
        mine = artifacts.register(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            artifact_type="report",
            name="race.json",
            data=b"mine",
            media_type="application/json",
        )
        db.commit()
    finally:
        event.remove(db, "before_flush", compete)
    versions = sorted(db.execute(select(Artifact.version).where(Artifact.name == "race.json")).scalars())
    assert competitor_done["value"] and versions == [1, 2] and mine.version == 2
