"""Legacy (pre-Phase 3) Boom runs: readable history only; creation and cancellation are retired."""

import os

import pytest

from src.boom.models import BoomEvent, BoomRun, BoomStage
from src.boom.models.enums import BoomRunStatus, StageName, StageStatus
from src.platform.models import MembershipRole
from src.platform.repositories import jobs as jobs_repo
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo

API_KEY = os.environ["API_KEY"]


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def legacy_run(db, project):
    job = jobs_repo.create(db, project_id=project.id, type_="boom_run", input_={"description": "a gym app"})
    run = BoomRun(project_id=project.id, job_id=job.id, status=BoomRunStatus.DONE, input={"description": "a gym app"})
    db.add(run)
    db.flush()
    db.add(BoomStage(run_id=run.id, name=StageName.INTENT, sequence=0, status=StageStatus.SUCCEEDED, input={}))
    for event_type in ("RUN_CREATED", "RUN_STARTED", "RUN_SUCCEEDED"):
        db.add(BoomEvent(run_id=run.id, event_type=event_type, payload={}))
    db.commit()
    return run


def test_legacy_runs_remain_readable(client, user, project, legacy_run):
    base = f"/platform/projects/{project.id}/runs"
    assert [r["id"] for r in client.get(base, headers=auth(user.id)).json()] == [legacy_run.id]
    body = client.get(f"{base}/{legacy_run.id}", headers=auth(user.id)).json()
    assert body["status"] == "done" and body["stages"][0]["name"] == "intent"


def test_legacy_event_history_replays_and_resumes(client, user, project, legacy_run):
    url = f"/platform/projects/{project.id}/runs/{legacy_run.id}/events"
    text = client.get(url, headers=auth(user.id)).text
    assert text.index("RUN_CREATED") < text.index("RUN_SUCCEEDED") and "STREAM_END" in text
    first_seq = int(text.split("\n")[0].removeprefix("id: "))
    resumed = client.get(f"{url}?after={first_seq}", headers=auth(user.id)).text
    assert "RUN_CREATED" not in resumed and "RUN_SUCCEEDED" in resumed


@pytest.mark.parametrize("suffix", ["", "/{run}/cancel"])
def test_creating_or_cancelling_legacy_runs_is_gone(client, user, project, legacy_run, suffix):
    path = f"/platform/projects/{project.id}/runs" + suffix.format(run=legacy_run.id)
    r = client.post(path, json={"description": "x"}, headers=auth(user.id))
    assert r.status_code == 410 and r.json()["code"] == "endpoint_retired"


def test_legacy_runs_are_isolated_across_organizations(client, db, project, legacy_run, other_user):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    for path in ("", f"/{legacy_run.id}", f"/{legacy_run.id}/events"):
        r = client.get(f"/platform/projects/{project.id}/runs{path}", headers=auth(other_user.id))
        assert r.status_code == 403
