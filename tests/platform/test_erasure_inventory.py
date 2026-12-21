import os

from src.platform.artifacts import service as artifacts
from src.platform.repositories import projects


def test_erasure_inventory_is_owner_only_and_scoped(client, db, project, user, other_user):
    sibling = projects.create(
        db,
        organization_id=project.organization_id,
        name="Sibling",
        slug="sibling",
        description=None,
    )
    for current, copies in [(project, 1), (sibling, 2)]:
        for index in range(copies):
            artifacts.register(
                db,
                organization_id=current.organization_id,
                project_id=current.id,
                artifact_type="test",
                name=f"test-{index}.json",
                data=b'{"private":"not exported"}',
                media_type="application/json",
                created_by=user.id,
            )
    db.commit()
    path = f"/platform/projects/{project.id}/erasure-inventory"
    headers = {"X-API-Key": os.environ["API_KEY"], "X-User-Id": user.id}
    result = client.get(path, headers=headers)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    counts = result.json()["direct_record_counts"]
    assert counts["artifacts"] == 1
    assert "pi_insight_limitations" in result.json()["dependent_tables"]
    assert "not exported" not in result.text
    assert client.get(path, headers={**headers, "X-User-Id": other_user.id}).status_code in {403, 404}
