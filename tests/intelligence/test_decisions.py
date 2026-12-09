"""Shared decision history, replay safety, tenant isolation and bounded AI context."""

from uuid import uuid4

from sqlalchemy import select

from src.intelligence.decision_memory import current_decisions
from src.intelligence.models import ProjectDecision
from src.platform.models import AuditLog, MembershipRole
from src.platform.repositories import organizations, projects
from tests.project_intel.test_workflow_api import auth


def note(**changes):
    return {
        "request_id": str(uuid4()),
        "title": "Use a queue",
        "decision": "Run work asynchronously",
        "rationale": "Keep request latency bounded",
        **changes,
    }


def test_journal_is_shared_only_with_project_members_and_replays_exactly(client, project, user, other_user, db):
    path = f"/v1/projects/{project.id}/decisions"
    body = note()
    assert client.get(path, headers=auth(other_user.id)).status_code == 403
    assert client.post(path, headers=auth(other_user.id), json=body).status_code == 403
    response = client.post(path, headers=auth(user.id), json=body)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["created_by"] == user.id
    assert client.post(path, headers=auth(user.id), json=body).json() == saved
    assert client.post(path, headers=auth(user.id), json={**body, "decision": "Changed"}).status_code == 409
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    response = client.get(path, headers=auth(other_user.id))
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["items"] == [saved]
    assert client.post(path, headers=auth(other_user.id), json=body).status_code == 409
    events = db.scalars(select(AuditLog).where(AuditLog.action == "project.decision.recorded")).all()
    assert len(events) == 1 and events[0].resource_id == saved["id"]
    assert client.patch(f"{path}/{saved['id']}", headers=auth(user.id), json={"decision": "overwrite"}).status_code in {
        404,
        405,
    }


def test_revisions_preserve_history_and_have_one_successor(client, project, user, db):
    path = f"/v1/projects/{project.id}/decisions"
    original = client.post(path, headers=auth(user.id), json=note()).json()
    revision = note(supersedes_id=original["id"], decision="Use bounded queue workers")
    latest = client.post(path, headers=auth(user.id), json=revision)
    assert latest.status_code == 201, latest.text
    assert client.post(path, headers=auth(user.id), json=revision).json() == latest.json()
    assert client.post(path, headers=auth(user.id), json=note(supersedes_id=original["id"])).status_code == 409
    rows = client.get(path, headers=auth(user.id)).json()["items"]
    assert len(rows) == 2
    assert next(row for row in rows if row["id"] == original["id"])["superseded_by"] == latest.json()["id"]
    assert db.get(ProjectDecision, original["id"]).decision == original["decision"]
    assert [row.id for row in current_decisions(db, project.id)] == [latest.json()["id"]]


def test_foreign_evidence_and_history_cannot_be_attached(client, project, user, db):
    foreign_org = organizations.create(db, name="Other", slug="other")
    foreign = projects.create(db, organization_id=foreign_org.id, name="Other", slug="other", description=None)
    foreign_note = ProjectDecision(
        project_id=foreign.id,
        created_by=user.id,
        title="Private other project",
        decision="Secret plan",
        rationale="Private",
    )
    db.add(foreign_note)
    db.commit()
    path = f"/v1/projects/{project.id}/decisions"
    assert client.post(path, headers=auth(user.id), json=note(supersedes_id=foreign_note.id)).status_code == 404
    assert client.post(path, headers=auth(user.id), json=note(analysis_id=str(uuid4()))).status_code == 404
    assert client.post(path, headers=auth(user.id), json=note(request_id=foreign_note.id)).status_code == 409
    assert current_decisions(db, project.id) == []
    for i in range(5):
        assert client.post(path, headers=auth(user.id), json=note(title=f"Decision {i}")).status_code == 201
    assert len(current_decisions(db, project.id)) == 3
    page = client.get(f"{path}?limit=2&offset=2", headers=auth(user.id)).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    assert client.get(f"{path}?limit=51", headers=auth(user.id)).status_code == 422


def test_notes_reject_credentials_and_oversized_or_blank_text(client, project, user):
    path = f"/v1/projects/{project.id}/decisions"
    for invalid in ({"title": " "}, {"decision": "x" * 1601}, {"rationale": "api_key=sk-" + "a" * 40}):
        response = client.post(path, headers=auth(user.id), json=note(**invalid))
        assert response.status_code == 422, response.text
    assert client.get(path, headers=auth(user.id)).json()["total"] == 0
