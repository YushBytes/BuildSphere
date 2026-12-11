"""Acquisition runs through the real API, database, worker, snapshots and graph."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from src.acquisition.network import Document
from src.platform.artifacts.models import Artifact
from src.platform.secrets import service as secrets
from src.platform.secrets.stores import MemorySecretStore, set_store_for_tests
from src.project_intel.models import RepositorySnapshot
from src.workflows import acquisition

from .fixtures import SAMPLE_REPO, make_zip
from .test_structured_sources import SPEC
from .test_workflow_api import _base, _run, _upload, auth, wired  # noqa: F401

pytestmark = pytest.mark.usefixtures("wired")


def test_specification_builds_real_snapshot_analysis_summary_and_graph(client, project, user, other_user):
    base, headers = _base(project), auth(user.id)
    start = client.post(f"{base}/imports/specification", content=SPEC, headers=headers)
    status, run = _run(client, project, user, start)
    assert status == "completed", run
    assert run["acquisition"]["source_type"] == "api"
    summary = client.get(f"{base}/acquisition/summary/{run['analysis_id']}", headers=headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["coverage"]["api_specifications"][0]["operations"] == 1
    assert summary.json()["snapshot"]["source_type"] == "api"
    assert (
        client.get(f"{base}/acquisition/summary/{run['analysis_id']}", headers=auth(other_user.id)).status_code == 403
    )
    assert client.get(f"{base}/acquisition/capabilities").status_code in {401, 403}


def test_same_upload_key_reuses_run_and_artifact_but_changed_bytes_conflict(client, db, project, user):
    headers = auth(user.id, **{"Idempotency-Key": "same-specification"})
    url = f"{_base(project)}/imports/specification"
    first = client.post(url, content=SPEC, headers=headers)
    assert first.status_code == 202, first.text
    count = db.scalar(select(func.count()).select_from(Artifact).where(Artifact.project_id == project.id))
    second = client.post(url, content=SPEC, headers=headers)
    assert second.status_code == 200 and second.json()["id"] == first.json()["id"]
    assert db.scalar(select(func.count()).select_from(Artifact).where(Artifact.project_id == project.id)) == count
    changed = client.post(url, content=SPEC.replace("Sample", "Changed"), headers=headers)
    assert changed.status_code == 409 and changed.json()["code"] == "idempotency_conflict"


def test_reanalysis_reuses_immutable_source_and_compatible_analysis(client, db, project, user):
    _, original = _run(client, project, user, _upload(client, project, user))
    response = client.post(f"{_base(project)}/snapshots/{original['snapshot_id']}/reanalyze", headers=auth(user.id))
    status, repeat = _run(client, project, user, response)
    assert status == "completed" and repeat["snapshot_id"] == original["snapshot_id"]
    assert repeat["analysis_id"] == original["analysis_id"]
    assert (
        db.scalar(
            select(func.count()).select_from(RepositorySnapshot).where(RepositorySnapshot.project_id == project.id)
        )
        == 1
    )


def test_archive_idempotency_is_content_based_not_new_artifact_identifier(client, project, user):
    data = make_zip(SAMPLE_REPO)
    first = _upload(client, project, user, data, **{"Idempotency-Key": "archive-content"})
    second = _upload(client, project, user, data, **{"Idempotency-Key": "archive-content"})
    assert first.status_code == 202 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    changed = _upload(
        client,
        project,
        user,
        make_zip({**SAMPLE_REPO, "added.py": "def added(): pass"}),
        **{"Idempotency-Key": "archive-content"},
    )
    assert changed.status_code == 409


def test_public_html_observation_is_not_private_source_intelligence(client, project, user, monkeypatch):
    calls = []

    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return Document(200, "text/html", b"<title>Actual title</title><script src='/app.js'></script>", {})

    monkeypatch.setattr(acquisition, "get", fetch)
    start = client.post(
        f"{_base(project)}/imports/website", json={"url": "https://example.com/"}, headers=auth(user.id)
    )
    status, run = _run(client, project, user, start)
    assert status == "completed", run
    assert len(calls) == 1 and calls[0][1]["max_bytes"] <= 512 * 1024
    assert run["acquisition"]["source_scope"] == "public metadata only; server implementation unavailable"
    summary = client.get(f"{_base(project)}/acquisition/summary/{run['analysis_id']}", headers=auth(user.id)).json()
    assert summary["coverage"]["public_observations"][0]["title"] == "Actual title"
    assert summary["coverage"]["symbols_extracted"] == 0


@pytest.mark.parametrize("body", [b"!!python/object/apply:os.system ['bad']", b"not an API", b"\xff"])
def test_invalid_specification_is_rejected_before_creating_run(client, project, user, body):
    response = client.post(f"{_base(project)}/imports/specification", content=body, headers=auth(user.id))
    assert response.status_code == 422 and response.json()["code"] == "invalid_api_specification"


def test_website_query_credentials_are_refused_before_worker(client, project, user):
    response = client.post(
        f"{_base(project)}/imports/website", json={"url": "https://example.com/?token=secret"}, headers=auth(user.id)
    )
    assert response.status_code == 422 and response.json()["code"] == "query_not_allowed"


def test_specification_size_limit_is_enforced_before_parsing(client, project, user):
    response = client.post(
        f"{_base(project)}/imports/specification", content=b"x" * (512 * 1024 + 1), headers=auth(user.id)
    )
    assert response.status_code == 413 and response.json()["code"] == "document_too_large"


@pytest.fixture()
def memory_store():
    MemorySecretStore.reset()
    set_store_for_tests(MemorySecretStore())
    yield
    set_store_for_tests(None)
    MemorySecretStore.reset()


def test_managed_repository_credential_is_server_side_scoped_and_revocable(
    db, project, user, memory_store, monkeypatch
):
    token = "github_pat_" + "a" * 40
    secret = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=None,
        name="REPOSITORY_READ",
        purpose="repository",
        value=token,
        user_id=user.id,
    )
    reference = f"secret:{secret.id}"
    observed = []

    def transport(url, headers, timeout):
        observed.append((url, headers))
        return 200, {}, json.dumps({"private": True, "full_name": "owner/private", "default_branch": "main"}).encode()

    from src.project_intel import github

    monkeypatch.setattr(github, "pinned_transport", transport)
    client = acquisition.github_client(db, project, user, reference)
    metadata = client.repository(github.parse_repository_url("https://github.com/owner/private"))
    assert metadata["visibility"] == "private" and token not in json.dumps(metadata)
    assert observed[0][1]["Authorization"] == f"Bearer {token}"
    secrets.revoke(
        db,
        secret.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        reason="test revocation",
    )
    with pytest.raises(secrets.SecretError):
        acquisition.github_client(db, project, user, reference)
    assert len(observed) == 1


def test_revocation_after_queue_is_rechecked_by_worker_before_any_private_network_call(
    client, db, project, user, memory_store, monkeypatch
):
    from src.project_intel import github

    secret = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=None,
        name="REPOSITORY_READ",
        purpose="repository",
        value="github_pat_" + "a" * 65,
        user_id=user.id,
    )
    response = client.post(
        f"{_base(project)}/imports/github",
        json={"repository_url": "https://github.com/acme/shop", "credential_ref": f"secret:{secret.id}"},
        headers=auth(user.id),
    )
    assert response.status_code == 202, response.text
    secrets.revoke(
        db,
        secret.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        reason="revoked before worker",
    )
    calls = []
    monkeypatch.setattr(github, "pinned_transport", lambda *args: calls.append(args))
    status, run = _run(client, project, user, response)
    assert status == "failed" and run["snapshot_id"] is None and calls == []
    assert next(task for task in run["tasks"] if task["key"] == "import")["error_code"] == "SECRET_NOT_USABLE"


def test_other_project_repository_secret_is_not_accepted(client, db, project, user, memory_store):
    from src.platform.repositories import projects

    other = projects.create(
        db, organization_id=project.organization_id, name="Other source", slug="other-source", description=None
    )
    db.commit()
    secret = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=other.id,
        environment_id=None,
        name="REPOSITORY_READ",
        purpose="repository",
        value="github_pat_" + "a" * 65,
        user_id=user.id,
    )
    response = client.post(
        f"{_base(project)}/imports/github",
        json={"repository_url": "https://github.com/acme/shop", "credential_ref": f"secret:{secret.id}"},
        headers=auth(user.id),
    )
    assert response.status_code == 404 and response.json()["code"] == "secret_not_found"


def test_archiving_after_queue_prevents_new_acquisition(client, db, project, user):
    response = _upload(client, project, user)
    project.archived_at = datetime.now(UTC)
    db.commit()
    status, run = _run(client, project, user, response)
    assert status == "failed" and run["snapshot_id"] is None
    assert next(task for task in run["tasks"] if task["key"] == "import")["error_code"] == "SOURCE_ACCESS_REVOKED"
