import os
from datetime import UTC, datetime
from uuid import UUID

import api  # noqa: F401 — Register the full schema before the disposable DB fixture runs.
import pytest

from src.config import get_settings
from src.platform.database import get_session_factory
from src.platform.erasure_worker import advance
from src.platform.models import Job, JobStatus, Project
from src.platform.repositories import projects
from src.platform.secrets.models import PlatformSecret
from src.platform.secrets.stores import MemorySecretStore, SecretStoreError, set_store_for_tests
from src.platform.services.errors import ConflictError
from src.platform.workspace import project_root


def test_erasure_fences_owner_and_resumes_after_database_removal(
    client, db, user, other_user, project, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("SANDBOX_BACKEND", "disabled")
    get_settings.cache_clear()
    try:
        project.archived_at = datetime.now(UTC)
        org_id, project_id = project.organization_id, project.id
        sibling = projects.create(db, organization_id=org_id, name="Sibling", slug="sibling", description=None)
        store = MemorySecretStore()
        set_store_for_tests(store)
        keys = {}
        for target in (project, sibling):
            secret = PlatformSecret(
                organization_id=org_id,
                project_id=target.id,
                scope_key=f"{org_id}/{target.id}/*",
                name="disposable",
                purpose="other",
                provider=store.name,
                current_version=1,
                path="pending",
            )
            db.add(secret)
            db.flush()
            secret.path = f"buildsphere/{org_id}/{secret.id}"
            store.put(secret.path, "disposable-test-value")
            keys[target.id] = secret.path
        db.commit()
        root = project_root(tmp_path, org_id, project_id)
        other = project_root(tmp_path, org_id, sibling.id)
        for path in (root, other):
            path.mkdir(parents=True)
            (path / "artifact").write_text("same contents", encoding="utf-8")
        headers = {"X-API-Key": os.environ["API_KEY"], "X-User-Id": user.id}
        url = f"/platform/projects/{project_id}/erasure"
        payload = {"target_project_id": project_id, "acknowledge_retention": True}
        denied = client.post(url, headers={**headers, "X-User-Id": other_user.id}, json=payload)
        assert denied.status_code in {403, 404}
        assert client.post(url, headers=headers, json={**payload, "acknowledge_retention": False}).status_code == 409
        job = Job(project_id=project_id, type="disposable", status=JobStatus.RUNNING)
        db.add(job)
        db.commit()
        assert client.post(url, headers=headers, json=payload).status_code == 409
        job.status = JobStatus.CANCELLED
        db.commit()
        requested = client.post(url, headers=headers, json=payload)
        assert requested.status_code == 202, requested.text
        receipt = requested.json()
        assert client.post(url, headers=headers, json=payload).json()["id"] == receipt["id"]
        assert client.get(f"/platform/projects/{project_id}", headers=headers).status_code == 409
        assert client.get(f"/platform/projects/{sibling.id}", headers=headers).status_code == 200
        operation = UUID(receipt["id"])
        destroy = store.destroy

        def interrupted_destroy(path):
            destroy(path)
            raise RuntimeError("disposable interruption after provider deletion")

        with monkeypatch.context() as fault, get_session_factory()() as interrupted:
            fault.setattr(store, "destroy", interrupted_destroy)
            with pytest.raises(RuntimeError, match="interruption"):
                advance(interrupted, operation, maintenance_confirmed=True)
        assert root.is_dir()
        with pytest.raises(SecretStoreError):
            store.get(keys[project_id], 1)
        assert store.get(keys[sibling.id], 1) == "disposable-test-value"
        with get_session_factory()() as maintenance:
            with pytest.raises(ConflictError):
                advance(maintenance, operation)
            assert advance(maintenance, operation, maintenance_confirmed=True) == "database-erased"
        assert not root.exists()
        with get_session_factory()() as resumed:
            assert advance(resumed, operation, maintenance_confirmed=True) == "completed"
            assert advance(resumed, operation, maintenance_confirmed=True) == "completed"
            assert resumed.get(Project, project_id) is None
            assert resumed.get(Project, sibling.id) is not None
        assert (other / "artifact").read_text(encoding="utf-8") == "same contents"
        completed = client.get(f"/platform/organizations/{org_id}/project-erasures/{project_id}", headers=headers)
        assert completed.json()["stage"] == "completed"
    finally:
        set_store_for_tests(None)
        get_settings.cache_clear()
