"""Composed reviews preserve project authorization, recorded scope and artifact integrity."""

import json
from uuid import uuid4

from sqlalchemy import select

import api
from src.platform.artifacts import service as artifacts
from src.platform.artifacts.models import Artifact
from src.platform.models import OrganizationMembership
from src.platform.repositories import projects
from tests.workflow_support import run_until_settled

from .test_workflow_api import analyzed, auth, wired  # noqa: F401 — reusable pipeline fixtures


def test_review_selects_checks_and_persists_verified_evidence(client, analyzed, project, user, other_user, db):  # noqa: F811
    path = f"/v1/projects/{project.id}/review-runs"
    payload = {"analysis_id": analyzed["analysis_id"], "checks": ["structure", "inventory"]}
    headers = auth(user.id, **{"Idempotency-Key": str(uuid4())})
    assert client.post(path, headers=auth(other_user.id), json=payload).status_code == 403
    assert client.post(path, headers=headers, json={**payload, "checks": ["execute_python"]}).status_code == 422
    assert client.post(path, headers=headers, json={**payload, "checks": ["inventory", "inventory"]}).status_code == 422
    response = client.post(path, headers=headers, json=payload)
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    assert client.post(path, headers=headers, json=payload).json()["id"] == run_id
    assert client.post(path, headers=headers, json={**payload, "checks": ["risks"]}).status_code == 409
    assert run_until_settled(api.app.state.boom_registry, run_id) == "completed"
    detail = client.get(f"/v1/projects/{project.id}/runs/{run_id}", headers=auth(user.id)).json()
    assert {t["key"]: t["status"] for t in detail["tasks"]} == {
        "inventory": "succeeded",
        "structure": "succeeded",
        "risks": "skipped",
        "report": "succeeded",
    }
    report = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.artifact_type == "project_review"))
    content = json.loads(artifacts.read(db, report).data)
    assert content["selected_checks"] == ["inventory", "structure"]
    assert content["snapshot_id"] == analyzed["snapshot_id"]
    assert content["evidence"]["inventory"]["files"] == 24
    assert content["evidence"]["structure"]["nodes_by_kind"]["endpoint"] > 0
    assert "risks" not in content["evidence"]


def test_foreign_analysis_and_revoked_membership_cannot_generate_report(client, analyzed, project, user, db):  # noqa: F811
    path = f"/v1/projects/{project.id}/review-runs"
    assert (
        client.post(path, headers=auth(user.id), json={"analysis_id": str(uuid4()), "checks": ["risks"]}).status_code
        == 404
    )
    other_project = projects.create(
        db, organization_id=project.organization_id, name="Other", slug="other", description=None
    )
    db.commit()
    assert (
        client.post(
            f"/v1/projects/{other_project.id}/review-runs",
            headers=auth(user.id),
            json={"analysis_id": analyzed["analysis_id"], "checks": ["risks"]},
        ).status_code
        == 404
    )
    response = client.post(
        path, headers=auth(user.id), json={"analysis_id": analyzed["analysis_id"], "checks": ["risks"]}
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    membership = db.scalar(select(OrganizationMembership).where(OrganizationMembership.user_id == user.id))
    db.delete(membership)
    db.commit()
    assert run_until_settled(api.app.state.boom_registry, run_id) == "failed"
    assert (
        db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.artifact_type == "project_review")) is None
    )
