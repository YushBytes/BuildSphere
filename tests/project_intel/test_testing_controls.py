"""Cancellation, reservation recovery and unavailable-isolation policy checks."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.project_intel.testing_models import UserTestingSession
from src.sandbox.runtime import RuntimeUnavailable
from src.workflows.user_testing_api import _alive, _execute, _plan, _reap

from .test_workflow_api import auth


@pytest.mark.parametrize("worker", [_plan, _execute])
def test_cancel_before_worker_start_removes_only_its_container_and_releases_slot(
    client, db, project, user, monkeypatch, worker
):
    row = UserTestingSession(
        id=str(uuid4()),
        project_id=project.id,
        owner_id=user.id,
        status="running",
        goal="Inspect the application",
        target={},
        plan={},
        evidence=[],
        slot=1,
        active_project=project.id,
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=3),
    )
    db.add(row)
    db.commit()
    removed = []

    class Runtime:
        def remove_preview(self, run_id):
            removed.append(run_id)
            return True

    monkeypatch.setattr("src.workflows.user_testing_api.PreviewRuntime.configured", lambda: Runtime())
    result = client.post(f"/v1/projects/{project.id}/user-testing/sessions/{row.id}/cancel", headers=auth(user.id))
    assert result.status_code == 200 and result.json()["status"] == "cancelling"
    assert not _alive(row.id)
    worker(row.id)
    db.refresh(row)
    assert row.status == "cancelled" and row.slot is None and row.active_project is None
    assert removed == [row.id]


def test_cleanup_failure_retains_capacity_until_removal_is_confirmed(db, project, user, monkeypatch):
    row = UserTestingSession(
        id=str(uuid4()),
        project_id=project.id,
        owner_id=user.id,
        status="cleanup_pending",
        goal="Inspect the application",
        target={},
        plan={},
        evidence=[],
        slot=1,
        active_project=project.id,
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    db.add(row)
    db.commit()

    def unavailable():
        raise RuntimeUnavailable("ISOLATION", "The hardened runtime is unavailable")

    monkeypatch.setattr("src.workflows.user_testing_api.PreviewRuntime.configured", unavailable)
    _reap(db, row)
    assert row.status == "cleanup_pending" and row.slot == 1

    class Runtime:
        def remove_preview(self, run_id):
            assert run_id == row.id
            return True

    monkeypatch.setattr("src.workflows.user_testing_api.PreviewRuntime.configured", lambda: Runtime())
    _reap(db, row)
    db.commit()
    assert row.status == "failed" and row.slot is None and row.active_project is None
