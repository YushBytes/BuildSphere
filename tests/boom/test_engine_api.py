"""Boom run API: read, cancel, resume, ordered resumable SSE, tenant isolation."""

import os

import pytest

import api as api_module
from src.boom.engine import service as svc
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo

from .conftest import drain

API_KEY = os.environ["API_KEY"]


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def wired(client, registry):  # noqa: F811
    api_module.app.state.boom_registry = registry
    yield client
    api_module.app.state.boom_registry = None


@pytest.fixture()
def run(db, registry, project, user):
    created, _ = svc.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type="test.diamond",
        actor_id=user.id,
    )
    return created


def _base(project):
    return f"/v1/projects/{project.id}/runs"


def test_list_and_get_run_with_tasks(wired, project, user, run):
    page = wired.get(_base(project), headers=auth(user.id)).json()
    assert page["total"] == 1 and page["items"][0]["id"] == run.id
    detail = wired.get(f"{_base(project)}/{run.id}", headers=auth(user.id)).json()
    assert detail["workflow_type"] == "test.diamond" and {t["key"] for t in detail["tasks"]} == {"a", "b", "c", "d"}
    assert {(d["source"], d["target"], d["condition"]) for d in detail["dependencies"]} == {
        ("a", "b", "succeeded"),
        ("a", "c", "succeeded"),
        ("b", "d", "succeeded"),
        ("c", "d", "succeeded"),
    }


def test_task_detail_shows_dependencies_and_attempts(wired, project, user, run, make_worker, db):
    drain(make_worker())
    detail = wired.get(f"{_base(project)}/{run.id}", headers=auth(user.id)).json()
    d_task = next(t for t in detail["tasks"] if t["key"] == "d")
    task = wired.get(f"{_base(project)}/{run.id}/tasks/{d_task['id']}", headers=auth(user.id)).json()
    assert {(x["task"], x["condition"]) for x in task["depends_on"]} == {("b", "succeeded"), ("c", "succeeded")}
    assert [a["status"] for a in task["attempts"]] == ["succeeded"] and task["result"]["deps"] == ["b", "c"]


def test_cancel_and_resume(wired, project, user, run):
    r = wired.post(f"{_base(project)}/{run.id}/cancel", headers=auth(user.id))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert wired.post(f"{_base(project)}/{run.id}/cancel", headers=auth(user.id)).status_code == 409
    r = wired.post(f"{_base(project)}/{run.id}/resume", headers=auth(user.id))
    assert r.status_code == 200 and r.json()["status"] in ("pending", "running")
    assert wired.post(f"{_base(project)}/{run.id}/resume", headers=auth(user.id)).status_code == 409


def test_events_stream_is_ordered_and_resumable(wired, project, user, run, make_worker):
    drain(make_worker())
    url = f"{_base(project)}/{run.id}/events"
    text = wired.get(url, headers=auth(user.id)).text
    ids = [int(line[4:]) for line in text.splitlines() if line.startswith("id: ")]
    assert ids[:-1] == list(range(1, len(ids)))  # gapless; the last id belongs to STREAM_END
    assert text.rstrip().splitlines()[-2] == "event: STREAM_END"
    resumed = wired.get(url, headers={**auth(user.id), "Last-Event-ID": str(ids[3])}).text
    resumed_ids = [int(line[4:]) for line in resumed.splitlines() if line.startswith("id: ")]
    assert resumed_ids[0] == ids[3] + 1 and "RUN_CREATED" not in resumed


def test_runs_are_isolated_across_organizations(wired, db, project, run, other_user):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    for method, path in [
        ("get", ""),
        ("get", f"/{run.id}"),
        ("get", f"/{run.id}/events"),
        ("post", f"/{run.id}/cancel"),
        ("post", f"/{run.id}/resume"),
    ]:
        r = getattr(wired, method)(f"{_base(project)}{path}", headers=auth(other_user.id))
        assert r.status_code == 403, (method, path)
    # Using their own project id with our run id: not found, nothing leaked.
    r = wired.get(f"/v1/projects/{project_b.id}/runs/{run.id}", headers=auth(other_user.id))
    assert r.status_code == 404


def test_registry_must_be_configured(client, project, user, run):  # noqa: F811
    api_module.app.state.boom_registry = None
    assert client.post(f"{_base(project)}/{run.id}/cancel", headers=auth(user.id)).status_code == 503
