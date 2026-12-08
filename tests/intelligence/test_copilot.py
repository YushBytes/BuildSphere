"""Exercise the HTTP, database and budget paths with an isolated recording provider."""

from uuid import uuid4

from src.intelligence import service
from src.llm import LLMClient
from src.platform.models import MembershipRole
from src.platform.repositories import organizations
from tests.project_intel.test_workflow_api import auth


def test_personal_project_history_and_request_replay(client, project, user, other_user, db, monkeypatch):
    prompts = []

    class RecordingClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            prompts.append(prompt)
            return "An answer from the isolated recording transport."

    monkeypatch.setattr(service, "get_provider", RecordingClient)
    path = f"/v1/projects/{project.id}/copilot/turns"
    body = {"request_id": str(uuid4()), "question": "What is the project status?"}
    assert client.get(path, headers=auth(other_user.id)).status_code == 403
    response = client.post(path, headers=auth(user.id), json=body)
    assert response.status_code == 200, response.text
    assert response.json()["context"]["project"] == project.name
    assert response.json()["status"] == "complete"
    assert client.post(path, headers=auth(user.id), json=body).json()["id"] == response.json()["id"]
    assert len(prompts) == 1
    assert client.get(path, headers=auth(user.id)).json() == [response.json()]
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    assert client.get(path, headers=auth(other_user.id)).json() == []
    assert client.post(path, headers=auth(other_user.id), json=body).status_code == 409
    assert client.post(path, headers=auth(user.id), json={**body, "analysis_id": str(uuid4())}).status_code == 404
    assert len(prompts) == 1
