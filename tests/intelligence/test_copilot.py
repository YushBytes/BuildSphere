"""Exercise the HTTP, database and budget paths with an isolated recording provider."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import select

import api
from src.boom.engine.models import WorkflowRun
from src.intelligence import service
from src.llm import LLMClient, LLMResponse
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole, OrganizationMembership
from src.platform.repositories import organizations
from src.workflows.definitions import build_registry
from tests.project_intel.test_workflow_api import auth
from tests.workflow_support import run_until_settled


@pytest.fixture(autouse=True)
def configured_registry(monkeypatch):
    """Do not inherit process-global registry mutations from unrelated API tests."""
    monkeypatch.setattr(api.app.state, "boom_registry", build_registry())


def settle_request(project_id, request_id):
    with get_session_factory()() as session:
        job = session.scalar(
            select(WorkflowRun).where(
                WorkflowRun.project_id == project_id,
                WorkflowRun.idempotency_key == f"copilot:{request_id}",
            )
        )
        run_id = job.id
    return run_until_settled(api.app.state.boom_registry, run_id)


def test_personal_project_history_and_request_replay(client, project, user, other_user, db, monkeypatch):
    prompts = []

    class RecordingClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            return "An answer from the isolated recording transport."

        def complete(self, request):
            prompts.append(request.prompt)
            return LLMResponse(text=self.generate(request.prompt), provider=self.provider_name, model=self.model_name)

    monkeypatch.setattr(service, "get_provider", RecordingClient)
    note_id = str(uuid4())
    recorded = client.post(
        f"/v1/projects/{project.id}/decisions",
        headers=auth(user.id),
        json={
            "request_id": note_id,
            "title": "Prefer queued work",
            "decision": "Use bounded workers",
            "rationale": "Responsiveness",
        },
    )
    assert recorded.status_code == 201, recorded.text
    path = f"/v1/projects/{project.id}/copilot/turns"
    body = {"request_id": str(uuid4()), "question": "What is the project status?"}
    assert client.get(path, headers=auth(other_user.id)).status_code == 403
    response = client.post(path, headers=auth(user.id), json=body)
    assert response.status_code == 202, response.text
    assert response.json()["context"]["project"] == project.name
    assert response.json()["status"] == "pending" and not prompts
    assert client.post(path, headers=auth(user.id), json=body).json()["id"] == response.json()["id"]
    assert settle_request(project.id, body["request_id"]) == "completed"
    history = client.get(path, headers=auth(user.id))
    assert history.headers["cache-control"] == "private, no-store"
    saved = history.json()[0]
    assert saved["status"] == "complete"
    assert len(prompts) == 1
    assert json.loads(prompts[0])["project_decisions"] == []
    events = client.get(f"{path}/{saved['id']}/events", headers=auth(user.id))
    assert events.status_code == 200 and "private, no-store" in events.headers["cache-control"]
    assert "event: TURN" in events.text and "event: STREAM_END" in events.text

    assert client.get(path, headers=auth(user.id)).json() == [saved]
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    assert client.get(path, headers=auth(other_user.id)).json() == []
    assert client.get(f"{path}/{saved['id']}/events", headers=auth(other_user.id)).status_code == 404
    assert client.post(path, headers=auth(other_user.id), json=body).status_code == 409
    assert client.post(path, headers=auth(user.id), json={**body, "analysis_id": str(uuid4())}).status_code == 404
    assert len(prompts) == 1
    no_memory = {"request_id": str(uuid4()), "question": "Answer without earlier conversation.", "use_history": False}
    assert client.post(path, headers=auth(user.id), json=no_memory).status_code == 202
    assert settle_request(project.id, no_memory["request_id"]) == "completed"
    assert json.loads(prompts[-1])["history"] == []
    followup = {
        "request_id": str(uuid4()),
        "question": "Recall our earlier project question.",
        "use_project_memory": True,
    }
    assert client.post(path, headers=auth(user.id), json=followup).status_code == 202
    assert settle_request(project.id, followup["request_id"]) == "completed"
    assert any(row[0] == body["question"] for row in json.loads(prompts[-1])["history"])
    assert json.loads(prompts[-1])["project_decisions"][0]["id"] == note_id
    memory_turn = next(
        row for row in client.get(path, headers=auth(user.id)).json() if row["id"] == followup["request_id"]
    )
    assert memory_turn["context"]["project_decision_ids"] == [note_id]
    assert client.post(path, headers=auth(user.id), json={**followup, "use_project_memory": False}).status_code == 409
    assert client.delete(path, headers=auth(other_user.id)).status_code == 204
    assert len(client.get(path, headers=auth(user.id)).json()) == 3
    assert client.delete(path, headers=auth(user.id)).status_code == 204
    assert client.get(path, headers=auth(user.id)).json() == []
    assert client.post(path, headers=auth(user.id), json=body).status_code == 409


def test_cancellation_keeps_the_provider_result_out_of_history(client, project, user, other_user, monkeypatch):
    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())

    class CancellingClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            foreign = client.post(f"{path}/{request_id}/cancel", headers=auth(other_user.id))
            assert foreign.status_code == 403
            response = client.post(f"{path}/{request_id}/cancel", headers=auth(user.id))
            assert response.status_code == 200 and response.json()["status"] == "cancelled"
            return "The cancelled response must never be persisted."

    monkeypatch.setattr(service, "get_provider", CancellingClient)
    response = client.post(
        path,
        headers=auth(user.id),
        json={
            "request_id": request_id,
            "question": "Explain this project.",
        },
    )
    assert response.status_code == 202, response.text
    assert settle_request(project.id, request_id) == "cancelled"
    saved = client.get(path, headers=auth(user.id)).json()[0]
    assert saved["status"] == "cancelled" and saved["answer"] is None


def test_worker_failure_settles_the_pending_turn(client, project, user, monkeypatch):
    from src.llm import LLMUnavailableError

    class UnavailableClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            raise LLMUnavailableError("Isolated provider failure.")

    monkeypatch.setattr(service, "get_provider", UnavailableClient)
    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())
    response = client.post(
        path,
        headers=auth(user.id),
        json={
            "request_id": request_id,
            "question": "Explain this project.",
        },
    )
    assert response.status_code == 202
    assert settle_request(project.id, request_id) == "failed"
    saved = client.get(path, headers=auth(user.id)).json()[0]
    assert saved["status"] == "failed" and saved["answer"] is None
    assert saved["failure_code"] == "PROVIDER_UNAVAILABLE"


def test_cancelling_queued_turn_does_not_call_provider(client, project, user, monkeypatch):
    def forbidden_provider():
        raise AssertionError("Cancelled queued work must never obtain a provider.")

    monkeypatch.setattr(service, "get_provider", forbidden_provider)
    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())
    response = client.post(
        path,
        headers=auth(user.id),
        json={
            "request_id": request_id,
            "question": "Explain this project.",
        },
    )
    assert response.status_code == 202
    assert client.delete(path, headers=auth(user.id)).status_code == 409
    with get_session_factory()() as session:
        job = session.scalar(
            select(WorkflowRun).where(
                WorkflowRun.project_id == project.id,
                WorkflowRun.idempotency_key == f"copilot:{request_id}",
            )
        )
        run_id = job.id
    assert (
        client.post(
            f"/v1/projects/{project.id}/runs/{run_id}/cancel",
            headers=auth(user.id),
        ).status_code
        == 409
    )
    assert client.post(f"{path}/{request_id}/cancel", headers=auth(user.id)).json()["status"] == "cancelled"
    assert settle_request(project.id, request_id) == "cancelled"


def test_stream_publishes_screened_paragraphs_and_withholds_split_credentials(client, project, user, monkeypatch):
    from src.workflows import copilot_api

    monkeypatch.setattr(copilot_api, "SSE_MAX_SECONDS", 0.02)
    monkeypatch.setattr(copilot_api, "SSE_POLL_SECONDS", 0.001)
    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())
    paragraph = "This explanation is based on the supplied project facts and remains a draft.\n\n"
    observed = []

    class StreamingClient(LLMClient):
        provider_name = "recording"
        model_name = "stream-contract"

        def generate(self, prompt):
            raise AssertionError("The streaming entry point is required.")

        def stream(self, request):
            yield LLMResponse(text=paragraph, provider=self.provider_name, model=self.model_name)
            observed.append(client.get(path, headers=auth(user.id)).json()[0])
            events = client.get(f"{path}/{request_id}/events", headers=auth(user.id))
            assert paragraph.strip() in events.text
            yield LLMResponse(text="Potential credential AKIAABCDE", provider=self.provider_name, model=self.model_name)
            assert client.get(path, headers=auth(user.id)).json()[0]["answer"] == paragraph.strip()
            yield LLMResponse(text="FGHIJKLMNOP\n\n", provider=self.provider_name, model=self.model_name)
            assert "AKIAABCDEFGHIJKLMNOP" not in client.get(path, headers=auth(user.id)).text

    monkeypatch.setattr(service, "get_provider", StreamingClient)
    response = client.post(
        path, headers=auth(user.id), json={"request_id": request_id, "question": "Explain this project."}
    )
    assert response.status_code == 202
    assert settle_request(project.id, request_id) == "completed"
    assert observed[0]["status"] == "pending" and observed[0]["answer"] == paragraph.strip()
    saved = client.get(path, headers=auth(user.id)).json()[0]
    assert saved["answer"] == "Sensitive output withheld."


def test_stream_cancellation_erases_partial_output_and_closes_provider(client, project, user, monkeypatch):
    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())
    closed = []

    class StreamingClient(LLMClient):
        provider_name = "recording"
        model_name = "stream-contract"

        def generate(self, prompt):
            raise AssertionError("The streaming entry point is required.")

        def stream(self, request):
            try:
                yield LLMResponse(
                    text="A first paragraph is generated from project status facts.\n\n",
                    provider=self.provider_name,
                    model=self.model_name,
                )
                assert client.get(path, headers=auth(user.id)).json()[0]["answer"]
                cancelled = client.post(f"{path}/{request_id}/cancel", headers=auth(user.id))
                assert cancelled.status_code == 200 and cancelled.json()["answer"] is None
                yield LLMResponse(
                    text="Late text must be discarded.", provider=self.provider_name, model=self.model_name
                )
            finally:
                closed.append(True)

    monkeypatch.setattr(service, "get_provider", StreamingClient)
    assert (
        client.post(
            path, headers=auth(user.id), json={"request_id": request_id, "question": "Explain this project."}
        ).status_code
        == 202
    )
    assert settle_request(project.id, request_id) == "cancelled"
    saved = client.get(path, headers=auth(user.id)).json()[0]
    assert saved["status"] == "cancelled" and saved["answer"] is None and closed == [True]


def test_private_stream_stops_when_membership_is_revoked(client, project, user, monkeypatch):
    from src.workflows import copilot_api

    path = f"/v1/projects/{project.id}/copilot/turns"
    request_id = str(uuid4())
    assert (
        client.post(
            path, headers=auth(user.id), json={"request_id": request_id, "question": "Explain the project."}
        ).status_code
        == 202
    )
    sessions = get_session_factory()
    reads = []

    def scoped_sessions():
        reads.append(True)
        if len(reads) == 2:
            with sessions() as db:
                membership = db.scalar(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == project.organization_id,
                        OrganizationMembership.user_id == user.id,
                    )
                )
                db.delete(membership)
                db.commit()
        return sessions()

    monkeypatch.setattr(copilot_api, "get_session_factory", lambda: scoped_sessions)
    monkeypatch.setattr(copilot_api, "SSE_POLL_SECONDS", 0.001)
    response = client.get(f"{path}/{request_id}/events", headers=auth(user.id))
    assert response.status_code == 200 and response.text.count("event: TURN") == 1
    assert '"status":"unavailable"' in response.text and len(reads) == 2
