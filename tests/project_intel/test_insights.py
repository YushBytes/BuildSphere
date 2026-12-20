# ruff: noqa: F811
"""Insights scope, immutable proof, identity and bounded inference regressions.

Synthetic HTTP/browser records in these unit tests are not runtime verification.
The opt-in hardened workflow and live frontend tests collect actual evidence.
"""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from src.llm.base import LLMResponse
from src.platform.artifacts import service as artifacts
from src.project_intel.backend_testing_models import BackendTestingRun
from src.project_intel.insights_models import InsightOccurrence
from src.project_intel.preview_models import PreviewSession
from src.project_intel.testing_models import UserTestingSession

from .test_private_preview import imported
from .test_workflow_api import auth, wired  # noqa: F401

SOURCE = {
    "app.py": (
        "from flask import Flask, jsonify\napp=Flask(__name__)\n"
        "@app.get('/health')\ndef health():\n    return jsonify(status='broken')\n"
    ),
    "requirements.txt": "Flask==3.1.3\n",
}


def retained(db, project, user, version, preview_id, passed=False, browser=False, environment=None):
    run_id = str(uuid4())
    now = datetime.now(UTC)
    target = {
        "kind": "preview",
        "authorized": True,
        "version_id": version,
        "preview_run_id": preview_id,
        "allowed_paths": ["/health"],
        "allowed_methods": ["GET"],
        "viewport": "desktop",
    }
    record = {
        "id": "E1" if browser else "H1",
        "title": "Validate health status",
        "status": 200,
        "method": "GET",
        "path": "/health",
        "step": 1,
        "iteration": 1,
        "identity": "none",
        "request_body": None,
        "passed": passed,
        "assertions": [
            {
                "kind": "json_equals",
                "pointer": "/status",
                "expected": "ok",
                "actual": "ok" if passed else "broken",
                "passed": passed,
            }
        ],
        "http_duration_ms": 2,
        "error": None,
        "measured_at": now.isoformat(),
        "comparison_environment": environment,
    }
    if browser:
        record = {
            "id": "E1",
            "phase": "execution",
            "title": "Check service result",
            "assertion": False,
            "attempted_step": {
                "action": "assert",
                "role": "heading",
                "name": "Service healthy",
                "expected": "Service healthy",
            },
            "path": "/",
            "error": "Expected service heading was not visible",
            "network": [{"method": "GET", "url": "http://preview.invalid/health", "status": 200}],
            "console": [],
        }
        screenshot = artifacts.register(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            artifact_type="unit-test-fixture",
            name=f"unit-{run_id}.png",
            data=b"explicit-unit-test-not-a-real-screenshot",
            media_type="image/png",
            created_by=user.id,
        )
        record.update(artifact_id=screenshot.id, sha256=screenshot.sha256)
    artifact = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="unit-test-fixture",
        name=f"unit-{run_id}.json",
        data=json.dumps(record, sort_keys=True).encode(),
        media_type="application/json",
        created_by=user.id,
        metadata={"version_id": version, "experiment": run_id, "testing_session": run_id},
    )
    if browser:
        record.update(structured_artifact_id=artifact.id, structured_sha256=artifact.sha256)
        row = UserTestingSession(
            id=run_id,
            project_id=project.id,
            owner_id=user.id,
            status="failed",
            goal="Validate the service heading",
            target=target,
            plan={"steps": [record["attempted_step"]]},
            plan_hash="a" * 64,
            evidence=[record],
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    else:
        record.update(artifact_id=artifact.id, sha256=artifact.sha256)
        row = BackendTestingRun(
            id=run_id,
            project_id=project.id,
            owner_id=user.id,
            status="passed" if passed else "failed",
            goal="Validate the health response contract",
            target=target,
            discovery={},
            plan={"steps": [{"category": "contract"}]},
            plan_hash="b" * 64,
            evidence=[record],
            repeats=1,
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    db.add(row)
    db.commit()
    return row


@pytest.fixture()
def observations(client, wired, db, project, user):
    version = imported(client, project, user, SOURCE)
    preview_id = str(uuid4())
    now = datetime.now(UTC)
    db.add(
        PreviewSession(
            project_id=project.id,
            owner_id=user.id,
            version_id=version,
            run_id=preview_id,
            stage="stopped",
            stack="flask",
            started_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    )
    db.commit()
    failed = retained(db, project, user, version, preview_id)
    passed = retained(db, project, user, version, preview_id, passed=True)
    browser = retained(db, project, user, version, preview_id, browser=True)
    return {
        "version": version,
        "failed": failed,
        "passed": passed,
        "browser": browser,
        "root": f"/v1/projects/{project.id}/insights",
    }


def capture(client, user, data, **extra):
    result = client.post(
        data["root"] + "/reviews", headers=auth(user.id), json={"version_id": data["version"], **extra}
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_evolution_requires_comparable_retained_test_proof(client, wired, db, project, user, other_user):
    """Synthetic test receipts exercise lifecycle rules. Imported snapshots are real."""
    versions = [imported(client, project, user, {**SOURCE, "README.md": f"Version {i}"}) for i in range(4)]
    root = f"/v1/projects/{project.id}/insights"
    for index, version in enumerate(versions):
        environment = {"image": "different-test-image" if index == 3 else "same-test-image", "Runtime": "runsc"}
        retained(db, project, user, version, str(uuid4()), passed=index in {1, 3}, environment=environment)
        capture(client, user, {"root": root, "version": version})

    def compare(before, after):
        response = client.get(
            root + "/evolution/validation-summary",
            params={"baseline": versions[before], "candidate": versions[after]},
            headers=auth(user.id),
        )
        assert response.status_code == 200, response.text
        return response.json()

    assert compare(0, 1)["findings"][0]["state"] == "verified resolved"
    assert compare(1, 2)["findings"][0]["state"] == "reintroduced"
    assert compare(2, 3)["findings"][0]["state"] == "potentially resolved"
    finding_id = compare(0, 1)["findings"][0]["id"]
    limitation = root + f"/evolution/versions/{versions[3]}/findings/{finding_id}/limitation"
    denied = client.put(limitation, headers=auth(other_user.id), json={"reason": "Known verification limitation"})
    assert denied.status_code in {403, 404}
    accepted = client.put(limitation, headers=auth(user.id), json={"reason": "Known verification limitation"})
    assert accepted.status_code == 200, accepted.text
    exported = compare(2, 3)
    assert exported["certification"] is False
    assert exported["findings"][0]["state"] == "accepted limitation"
    assert "comparison_environment" not in json.dumps(exported)


def test_correlates_real_source_and_retained_test_contracts_without_promoting_causes(
    client, observations, user, other_user
):
    row = capture(client, user, observations)
    finding = next(item for item in row["findings"] if item["handoff"] and item["handoff"]["tool"] == "backend-testing")
    assert finding["state"] == "contradictory" and finding["counter_evidence_ids"]
    features = {item["feature"] for item in row["evidence"] if item["id"] in finding["evidence_ids"]}
    assert {"source", "api", "browser", "runtime"} <= features
    assert all(item["version_id"] == observations["version"] for item in row["evidence"])
    assert row["readiness"]["certification"] is False and row["readiness"]["mandatory_release_gates"]
    again = capture(client, user, observations, objective="security")
    repeat = next(item for item in again["findings"] if item["fingerprint"] == finding["fingerprint"])
    assert repeat["id"] == finding["id"]
    history = client.get(observations["root"] + f"/findings/{finding['id']}/history", headers=auth(user.id)).json()
    assert len(history["items"]) == 2
    usability = capture(client, user, observations, objective="usability")
    assert usability["findings"][0]["handoff"]["tool"] == "user-testing"
    assert usability["findings"][0]["objective_match"] is True
    assert client.get(observations["root"] + f"/reviews/{row['id']}", headers=auth(other_user.id)).status_code in {
        403,
        404,
    }
    prompt = client.get(
        observations["root"] + f"/reviews/{row['id']}/findings/{finding['id']}/improvement", headers=auth(user.id)
    ).json()
    assert prompt["executed"] is False and observations["version"] in prompt["prompt"]
    assert "UNVERIFIED" in prompt["prompt"] and "separate owner authorization" in prompt["prompt"]
    context = client.get(
        observations["root"] + f"/reviews/{row['id']}/findings/{finding['id']}/native-context", headers=auth(user.id)
    ).json()
    assert (
        context["authorization_required"]
        and context["target"]["preview_run_id"] == observations["failed"].target["preview_run_id"]
    )


def test_excludes_tampered_proof_and_never_reuses_another_version(client, observations, db, project, user):
    row = observations["browser"]
    row.evidence = [{**row.evidence[0], "assertion": True}]
    db.commit()
    result = capture(client, user, observations)
    assert result["coverage"]["browser"]["status"] == "partial" and result["coverage"]["browser"]["records"] == 0
    second = imported(client, project, user, {**SOURCE, "README.md": "A new immutable version"})
    fresh = capture(client, user, {**observations, "version": second})
    assert fresh["coverage"]["api"]["records"] == 0 and fresh["coverage"]["browser"]["records"] == 0
    assert all(item["version_id"] == second for item in fresh["evidence"])


def test_different_credential_profiles_are_not_comparable_counter_evidence(client, observations, db, user):
    passed = db.scalar(
        select(BackendTestingRun).where(
            BackendTestingRun.project_id == observations["failed"].project_id,
            BackendTestingRun.status == "passed",
        )
    )
    passed.target = {**passed.target, "credentials": {"primary": "secret:different-profile-reference"}}
    db.commit()
    result = capture(client, user, observations)
    finding = next(
        item for item in result["findings"] if item["handoff"] and item["handoff"]["tool"] == "backend-testing"
    )
    assert finding["state"] == "observed" and finding["counter_evidence_ids"] == []


def test_validates_native_model_citations_and_recovers_without_fabrication(client, observations, user, monkeypatch, db):
    review = capture(client, user, observations)
    finding = review["findings"][0]
    supplied = []

    def complete(self, request):
        data = json.loads(request.prompt)
        supplied.append(data)
        return LLMResponse(
            text=json.dumps(
                {
                    "story": "The retained observations disagree on the reviewed expectation.",
                    "impact": "The recorded expectation was not met.",
                    "possible_cause": "The response mapping may need inspection.",
                    "recommended_action": "Inspect the original assertion and response mapping.",
                    "uncertainty": "The root cause and internal execution remain unverified.",
                    "evidence_ids": [data["evidence"][0]["id"]],
                    "revalidation_goal": "Revalidate the same health expectation with fresh disposable state.",
                }
            ),
            provider="explicit-unit-double",
            model="not-runtime-ai",
        )

    monkeypatch.setattr("src.workflows.insights_api.OllamaClient.complete", complete)
    root = observations["root"] + f"/reviews/{review['id']}/findings/{finding['id']}/interpret"
    result = client.post(root, headers=auth(user.id))
    assert result.status_code == 200, result.text
    inferred = next(item for item in result.json()["findings"] if item["id"] == finding["id"])["inference"]
    assert inferred["root_cause_verified"] is False and inferred["category"] == "AI-inferred"
    assert len(json.dumps(supplied[0]).encode()) <= 4400

    def corrupt(self, request):
        result = complete(self, request)
        data = json.loads(result.text)
        data["evidence_ids"] = ["invented"]
        return LLMResponse(text=json.dumps(data), provider="unit", model="unit")

    monkeypatch.setattr("src.workflows.insights_api.OllamaClient.complete", corrupt)
    assert client.post(root, headers=auth(user.id)).status_code == 503
    occurrence = db.scalar(
        select(InsightOccurrence).where(
            InsightOccurrence.finding_id == finding["id"], InsightOccurrence.review_id == review["id"]
        )
    )
    db.refresh(occurrence)
    assert occurrence.inference["root_cause_verified"] is False


def test_story_uses_scoped_citations_and_retains_previous_story_on_failure(client, observations, user, monkeypatch):
    review = capture(client, user, observations)

    def complete(self, request):
        evidence = json.loads(request.prompt)["evidence"]
        return LLMResponse(
            text=json.dumps(
                {
                    "narrative": "Source declarations and retained tests are present; broader behavior is unverified.",
                    "uncertainty": "These bounded observations do not certify the project or establish a root cause.",
                    "evidence_ids": [evidence[0]["id"]],
                }
            ),
            provider="explicit-unit-double",
            model="not-runtime-ai",
        )

    monkeypatch.setattr("src.workflows.insights_api.OllamaClient.complete", complete)
    path = observations["root"] + f"/reviews/{review['id']}/story"
    response = client.post(path, headers=auth(user.id))
    assert response.status_code == 200, response.text
    previous = response.json()["story"]
    assert previous["category"] == "AI-inferred"

    def unavailable(self, request):
        raise ValueError("Controlled provider outage")

    monkeypatch.setattr("src.workflows.insights_api.OllamaClient.complete", unavailable)
    assert client.post(path, headers=auth(user.id)).status_code == 503
    retained = client.get(observations["root"] + f"/reviews/{review['id']}", headers=auth(user.id))
    assert retained.json()["story"] == previous
    assert retained.headers["cache-control"] == "private, no-store"


def test_missing_scope_and_unknown_actions_fail_without_creating_evidence(client, observations, user):
    root = observations["root"]
    invalid = {"version_id": observations["version"], "required": [], "execute_remediation": True}
    assert client.post(root + "/reviews", headers=auth(user.id), json=invalid).status_code == 422
    assert client.post(root + "/reviews", json={"version_id": observations["version"]}).status_code in {401, 403}
    row = capture(client, user, observations)
    assert row["readiness"]["certification"] is False
    assert client.get(root + f"/reviews/{row['id']}/evidence/invented", headers=auth(user.id)).status_code == 404
    assert client.post(root + f"/reviews/{row['id']}/apply", headers=auth(user.id)).status_code in {404, 405}


def test_capture_records_unavailable_logs_without_inventing_runtime_evidence(client, observations, user, monkeypatch):
    def unavailable():
        raise ValueError("No adequate runtime")

    monkeypatch.setattr("src.sandbox.insights_evidence.PreviewRuntime.configured", unavailable)
    row = capture(client, user, observations, capture_runtime_logs=True)
    assert row["coverage"]["runtime"]["status"] == "partial"
    assert not any(item["proof"] for item in row["evidence"] if item["feature"] == "runtime")
    assert all(item["category"] != "AI-inferred" for item in row["evidence"])


def test_quality_report_binding_and_explicit_recovery_association(client, observations, db, project, user):
    """Synthetic legacy records exercise adapter integrity, not actual check execution."""
    from src.boom.engine.models import WorkflowRun
    from src.quality.models import QualityEvidence, QualityFinding, QualityReport, QualityRun
    from src.recovery.models import RecoveryCase

    now = datetime.now(UTC)
    quality = QualityRun(
        organization_id=project.organization_id,
        project_id=project.id,
        run_id=db.scalar(select(WorkflowRun.id).limit(1)),
        status="completed",
        profile_id="quick",
        profile_version=1,
        guardian_version="unit",
        input_kind="snapshot",
        snapshot_id=observations["version"],
        verification_workspace_id=str(uuid4()),
        revision_sha256="a" * 64,
        gate_outcome="FAIL",
        created_by=user.id,
    )
    db.add(quality)
    db.flush()
    proof_artifact = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="explicit-unit-fixture",
        name="unit-check.json",
        data=b'{"unit_only":true}',
        media_type="application/json",
        created_by=user.id,
    )
    proof = QualityEvidence(
        quality_run_id=quality.id,
        project_id=project.id,
        kind="report",
        artifact_id=proof_artifact.id,
        sha256=proof_artifact.sha256,
        description="Synthetic adapter proof",
        created_at=now,
    )
    db.add(proof)
    db.flush()
    finding = QualityFinding(
        quality_run_id=quality.id,
        project_id=project.id,
        check_id="tests",
        fingerprint="b" * 24,
        rule="tests.failed",
        rule_version="1",
        category="tests",
        severity="high",
        confidence="high",
        kind="tool_result",
        state="new",
        title="Controlled expectation failed",
        description="Unit fixture only",
        recommendation="Review the expectation",
        evidence_ids=[proof.id],
        revision_sha256="a" * 64,
        first_seen_at=now,
        last_seen_at=now,
        created_at=now,
    )
    db.add(finding)
    db.flush()
    document = {
        "run": {"id": quality.id, "project_id": project.id, "organization_id": project.organization_id},
        "gate": {"outcome": "FAIL"},
        "findings": [
            {
                "id": finding.id,
                **{
                    key: getattr(finding, key)
                    for key in ["fingerprint", "rule", "kind", "title", "path", "evidence_ids"]
                },
            }
        ],
    }
    report = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="explicit-unit-fixture",
        name="unit-quality-report.json",
        data=json.dumps(document).encode(),
        media_type="application/json",
        created_by=user.id,
        metadata={"quality_run_id": quality.id, "revision_sha256": quality.revision_sha256},
    )
    db.add(
        QualityReport(
            quality_run_id=quality.id,
            project_id=project.id,
            format="json",
            artifact_id=report.id,
            sha256=report.sha256,
            created_at=now,
        )
    )
    recovery = RecoveryCase(
        organization_id=project.organization_id,
        project_id=project.id,
        state="awaiting_approval",
        origin="quality",
        quality_run_id=quality.id,
        target_fingerprints=[finding.fingerprint],
        category="tests",
        severity="high",
        description="Synthetic prior diagnosis",
        snapshot_id=observations["version"],
        base_workspace_id=str(uuid4()),
        base_revision_sha256=quality.revision_sha256,
        current_revision_sha256=quality.revision_sha256,
        policy_version="unit",
        diagnosis={"possible_cause": "Unverified test mapping"},
        created_by=user.id,
    )
    db.add(recovery)
    db.commit()
    result = capture(client, user, observations)
    quality_findings = [
        item
        for item in result["findings"]
        if any(
            evidence["feature"] == "quality" and evidence["id"] in item["evidence_ids"]
            for evidence in result["evidence"]
        )
    ]
    assert len(quality_findings) == 1  # No duplicate generic gate warning.
    assert any(edge["kind"].startswith("explicit finding reference") for edge in result["relationships"])
    assert next(item for item in result["evidence"] if item["feature"] == "recovery")["category"] == "AI-inferred"
    assert recovery.state == "awaiting_approval" and recovery.proposals_generated == 0
    finding.title = "Altered outside the retained report"
    db.commit()
    changed = capture(client, user, observations)
    assert changed["coverage"]["quality"]["status"] == "partial"
    assert not any(item["summary"] == finding.title for item in changed["evidence"])
