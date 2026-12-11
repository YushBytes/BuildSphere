"""Opt-in capture of the real V3 workspace contract, never a production demo seed."""

from tests.platform.conftest import client, db, organization, project, user  # noqa: F401

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_workspace(client, db, project, user):  # noqa: F811
    project.name = "Gym Booking"
    project.description = "A project used only for isolated frontend contract verification."
    db.commit()
    headers = {"X-API-Key": "test-api-key", "X-User-Id": user.id}
    save(
        "workspace_portfolio",
        client.get(f"/platform/organizations/{project.organization_id}/workspace", headers=headers),
    )
    save("workspace_project", client.get(f"/platform/projects/{project.id}/workspace", headers=headers))
