"""V3 portfolio boundaries, deterministic entry and persisted navigation across both databases."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select

from src.boom.engine.models import WorkflowRun
from src.platform.models import MembershipRole, OrganizationMembership, Project
from src.project_intel.models import ProjectAnalysis, ProjectVisit, RepositorySnapshot, SnapshotFile
from src.project_intel.portfolio import portfolio_page


def headers(user):
    return {"X-API-Key": "test-api-key", "X-User-Id": user.id}


def source(db, project, suffix="a", status="ready"):
    snapshot = RepositorySnapshot(
        project_id=project.id,
        organization_id=project.organization_id,
        source_type="github",
        repository_url="https://github.com/example/relay",
        manifest_sha256=suffix * 64,
        file_count=2,
        total_bytes=100,
        languages={"Python": 2},
        skipped={},
        status="ready",
    )
    db.add(snapshot)
    db.flush()
    db.add_all(
        [
            SnapshotFile(
                snapshot_id=snapshot.id,
                path=path,
                sha256="b" * 64,
                size_bytes=50,
                language="Python",
                category="source",
                content_status="stored",
            )
            for path in ["app/api.py", "lib/core.py"]
        ]
    )
    db.add(
        ProjectAnalysis(
            snapshot_id=snapshot.id,
            project_id=project.id,
            organization_id=project.organization_id,
            analyzer_version="fixture",
            status=status,
        )
    )
    db.commit()
    return snapshot


def test_collection_reads_real_metadata_and_bounds_page(client, db, project, user):
    snapshot = source(db, project)
    db.add(Project(organization_id=project.organization_id, name="Zebra", slug="zebra"))
    db.commit()
    url = f"/platform/organizations/{project.organization_id}/workspace"
    result = client.get(url, headers=headers(user), params={"q": project.name, "limit": 1}).json()
    assert result["total"] == 1 and len(result["items"]) == 1
    item = result["items"][0]
    assert item["source"]["id"] == snapshot.id and item["analysis_state"] == "ready"
    assert item["preview"] == [
        {"path": "app/api.py", "language": "Python"},
        {"path": "lib/core.py", "language": "Python"},
    ]
    assert result["summary"]["total"] == 2
    assert client.get(url, headers=headers(user), params={"language": "Rust"}).json()["total"] == 0
    assert client.get(url, headers=headers(user), params={"language": "Python"}).json()["total"] == 1
    assert client.get(url, headers=headers(user), params={"limit": 999}).status_code == 422
    assert client.get(url, headers=headers(user), params={"state": "imaginary"}).status_code == 422
    assert client.get(url, headers=headers(user), params={"offset": 100}).json()["items"] == []


def test_portfolio_never_leaks_other_workspace_and_wildcards_are_literal(client, db, project, user, other_user):
    source(db, project)
    url = f"/platform/organizations/{project.organization_id}/workspace"
    assert client.get(url, headers=headers(other_user)).status_code == 403
    assert client.get(url, headers={"X-API-Key": "test-api-key"}).status_code == 401
    assert client.get(url, headers=headers(user), params={"q": "%"}).json()["total"] == 0
    assert (
        client.post(
            url + "/classify", headers=headers(other_user), json={"text": "https://github.com/example/relay"}
        ).status_code
        == 403
    )


def test_visit_restores_version_and_older_navigation_cannot_overwrite(client, db, project, user, other_user):
    version = source(db, project)
    now = datetime.now(UTC)
    url = f"/platform/projects/{project.id}/visit"
    body = {"tool": "understand", "version_id": version.id, "observed_at": now.isoformat()}
    assert client.post(url, headers=headers(user), json=body).status_code == 200
    assert client.post(url, headers=headers(other_user), json=body).status_code == 403
    assert client.post(url, headers=headers(user), json={**body, "user_id": other_user.id}).status_code == 422
    assert (
        client.post(
            url,
            headers=headers(user),
            json={"tool": "overview", "observed_at": (now - timedelta(seconds=2)).isoformat()},
        ).status_code
        == 200
    )
    result = client.get(f"/platform/organizations/{project.organization_id}/workspace", headers=headers(user)).json()
    recent = result["recent"][0]["recent"]
    assert recent["tool"] == "understand" and recent["href"].endswith("?version=" + version.id)
    assert len(db.scalars(select(ProjectVisit)).all()) == 1


def test_visit_rejects_foreign_version_and_unsafe_destination(client, db, project, user):
    other = Project(organization_id=project.organization_id, name="Other", slug="other")
    db.add(other)
    db.commit()
    version = source(db, other)
    url = f"/platform/projects/{project.id}/visit"
    now = datetime.now(UTC).isoformat()
    assert (
        client.post(
            url, headers=headers(user), json={"tool": "understand", "version_id": version.id, "observed_at": now}
        ).status_code
        == 404
    )
    assert client.post(url, headers=headers(user), json={"tool": "//evil.test", "observed_at": now}).status_code == 422
    assert (
        client.post(
            url,
            headers=headers(user),
            json={"tool": "overview", "observed_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("https://github.com/example/relay", "github"),
        ("https://example.test", "website"),
        ("https://example.test/api/v1", "api_url"),
        ('{"openapi":"3.1.0","paths":{}}', "api_specification"),
        ("Help me understand the checkout flow", "intent"),
    ],
)
def test_deterministic_input_never_fetches_or_infers(client, db, project, user, text, kind):
    source(db, project)
    response = client.post(
        f"/platform/organizations/{project.organization_id}/workspace/classify",
        headers=headers(user),
        json={"text": text},
    )
    assert response.status_code == 200
    assert response.json()["kind"] == kind and response.json()["fetched"] is False
    if kind == "github":
        assert response.json()["duplicates"][0]["id"] == project.id


def test_restore_reuses_project_and_admin_permission(client, db, project, user, other_user):
    h = headers(user)
    base = f"/platform/projects/{project.id}"
    db.add(
        OrganizationMembership(
            organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
        )
    )
    db.commit()
    assert client.post(base + "/archive", headers=h).json()["is_archived"]
    assert client.post(base + "/restore", headers=headers(other_user)).status_code == 403
    assert client.patch(base, headers=h, json={"organization_id": "forged"}).status_code == 422
    assert client.post(base + "/restore", headers=h).json()["id"] == project.id
    assert client.post(base + "/restore", headers=h).json()["is_archived"] is False


def test_latest_repository_run_controls_attention_without_fake_progress(client, db, project, user):
    source(db, project)
    run = WorkflowRun(
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type="repository_analysis",
        workflow_version=1,
        status="failed",
        input={},
        error_code="IMPORT_FAILED",
    )
    db.add(run)
    db.commit()
    result = client.get(f"/platform/organizations/{project.organization_id}/workspace", headers=headers(user)).json()
    assert result["items"][0]["analysis_state"] == "failed"
    assert result["attention"][0]["run"]["status"] == "failed"
    assert "progress" not in result["attention"][0]


def test_query_count_stays_bounded_as_collection_grows(db, project, user):
    for i in range(80):
        db.add(Project(organization_id=project.organization_id, name=f"Project {i}", slug=f"project-{i}"))
    db.commit()
    statements = []

    def count(*args):
        statements.append(args[2])

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        page = portfolio_page(db, organization_id=project.organization_id, user=user, limit=12)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(page["items"]) == 12 and page["total"] == 81
    assert len(statements) <= 10
