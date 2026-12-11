"""Opt-in Phase 5 fixtures captured from the real API and deterministic worker."""

from tests.platform.conftest import client, db, organization, project, user  # noqa: F401
from tests.project_intel.test_workflow_api import _base, _run, _upload, auth, wired  # noqa: F401

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_acquisition(client, project, user, wired):  # noqa: F811
    base, headers = _base(project), auth(user.id)
    save("acquisition_capabilities", client.get(f"{base}/acquisition/capabilities", headers=headers))
    start = _upload(client, project, user)
    save("acquisition_pending", start)
    status, run = _run(client, project, user, start)
    assert status == "completed"
    save("acquisition_completed", run)
    save("acquisition_summary", client.get(f"{base}/acquisition/summary/{run['analysis_id']}", headers=headers))
    save("acquisition_snapshot", client.get(f"{base}/snapshots/{run['snapshot_id']}", headers=headers))
    save("acquisition_files", client.get(f"{base}/snapshots/{run['snapshot_id']}/files?limit=12", headers=headers))
