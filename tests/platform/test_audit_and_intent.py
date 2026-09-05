import pytest

from src.platform.models import JobStatus
from src.platform.repositories import audit_logs as audit_logs_repo
from src.platform.services import audit, intent as intent_service, projects as projects_service


def test_audit_record_creates_entry(db, user, organization):
    entry = audit.record(
        db, action="organization.created", resource_type="organization",
        resource_id=organization.id, organization_id=organization.id, user_id=user.id,
    )
    assert entry.id is not None
    assert entry.action == "organization.created"


def test_audit_refuses_forbidden_metadata_keys(db, user, organization):
    with pytest.raises(ValueError):
        audit.record(
            db, action="x", resource_type="x", resource_id="x",
            metadata={"api_key": "should-never-be-here"},
        )


def test_organization_creation_is_audited(db, user):
    from src.platform.services import organizations as organizations_service
    org = organizations_service.create_organization(db, name="Acme", slug=None, creator=user)
    logs = audit_logs_repo.list_for_organization(db, org.id)
    actions = {log.action for log in logs}
    assert "organization.created" in actions


def test_project_lifecycle_actions_are_audited(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )
    from src.platform.models import ProjectStatus
    projects_service.update_project(db, project=project, status=ProjectStatus.BUILDING, actor=user)
    projects_service.archive_project(db, project=project, actor=user)

    from src.platform.repositories import audit_logs as audit_logs_repo
    logs = audit_logs_repo.list_for_project(db, project.id)
    actions = [log.action for log in logs]
    assert "project.created" in actions
    assert "project.updated" in actions
    assert "project.archived" in actions


# ── Intent manifest integration ─────────────────────────────────────────
def test_run_intent_parse_creates_succeeded_job(db, user, organization, llm_factory, valid_manifest_json):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )

    import src.platform.services.intent as intent_module
    original_parse = intent_module.parse_intent

    def fake_parse_intent(description):
        import json
        return json.loads(valid_manifest_json)

    intent_module.parse_intent = fake_parse_intent
    try:
        job = intent_service.run_intent_parse(db, project=project, description="a gym", actor=user)
    finally:
        intent_module.parse_intent = original_parse

    assert job.status == JobStatus.SUCCEEDED
    assert job.result["business_type"] == "gym"
    assert job.started_at is not None
    assert job.completed_at is not None


def test_run_intent_parse_records_failure(db, user, organization):
    project = projects_service.create_project(
        db, organization_id=organization.id, name="Site", slug=None, description=None, actor=user
    )

    import src.platform.services.intent as intent_module
    original_parse = intent_module.parse_intent

    def failing_parse_intent(description):
        raise ValueError("Gemini returned non-JSON output:\nboom")

    intent_module.parse_intent = failing_parse_intent
    try:
        job = intent_service.run_intent_parse(db, project=project, description="a gym", actor=user)
    finally:
        intent_module.parse_intent = original_parse

    assert job.status == JobStatus.FAILED
    assert job.error is not None
    assert job.result is None
