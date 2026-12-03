"""Artifact registry: hashing, dedup, idempotent registration, integrity verification, tenant isolation."""

import hashlib
import os
from pathlib import Path

import pytest

from src.config import get_settings
from src.platform.artifacts import service as artifacts
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.workspace import project_root

API_KEY = os.environ["API_KEY"]


def auth(user_id):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


def _register(db, project, data=b'{"plan": 1}', **kwargs):
    kwargs.setdefault("name", "plan.json")
    row = artifacts.register(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        artifact_type="engineering_plan",
        data=data,
        media_type="application/json",
        **kwargs,
    )
    db.commit()
    return row


def _blob(row) -> Path:
    return project_root(Path(get_settings().workspace_root), row.organization_id, row.project_id) / row.storage_ref


def test_register_hashes_versions_and_dedupes_content(db, project):
    a = _register(db, project)
    b = _register(db, project)
    c = _register(db, project, data=b"other")
    assert a.sha256 == hashlib.sha256(b'{"plan": 1}').hexdigest() and a.size_bytes == 11
    assert (a.version, b.version, c.version) == (1, 2, 3)
    assert a.storage_ref == b.storage_ref != c.storage_ref  # identical content stored once
    assert artifacts.read(db, a).data == b'{"plan": 1}'


def test_registration_is_idempotent_per_task_and_conflicts_on_new_content(db, project):
    first = _register(db, project, task_id="t-1")
    again = _register(db, project, task_id="t-1")
    assert again.id == first.id
    with pytest.raises(artifacts.ArtifactConflict):
        _register(db, project, task_id="t-1", data=b"changed")


def test_tampered_or_missing_content_fails_verification(db, project):
    row = _register(db, project)
    _blob(row).write_bytes(b'{"plan": 2}')
    assert not artifacts.verify(db, row)
    with pytest.raises(artifacts.ArtifactIntegrityError):
        artifacts.read(db, row)
    # Re-registering the same content repairs the damaged shared blob.
    _register(db, project)
    assert artifacts.verify(db, row)
    _blob(row).unlink()
    assert not artifacts.verify(db, row)


def test_limits(db, project, monkeypatch):
    monkeypatch.setattr(artifacts, "MAX_ARTIFACT_BYTES", 10)
    with pytest.raises(artifacts.ArtifactError, match="exceeds"):
        _register(db, project, data=b"x" * 11)
    with pytest.raises(artifacts.ArtifactError, match="metadata"):
        _register(db, project, data=b"x", metadata={"k": "v" * 5000})


def test_untrusted_ids_never_become_paths(db, project):
    with pytest.raises(Exception):  # noqa: B017 — UnsafePathError/ValueError from workspace validation
        artifacts.register(
            db,
            organization_id="../../etc",
            project_id=project.id,
            artifact_type="x",
            name="n",
            data=b"x",
            media_type="text/plain",
        )


def test_api_lists_and_serves_verified_content(client, db, project, user):
    row = _register(db, project, run_id="r-1", metadata={"source": "test"})
    base = f"/v1/projects/{project.id}/artifacts"
    page = client.get(base, headers=auth(user.id)).json()
    assert page["total"] == 1 and page["items"][0]["metadata"] == {"source": "test"}
    assert client.get(f"{base}?run_id=other", headers=auth(user.id)).json()["total"] == 0
    meta = client.get(f"{base}/{row.id}", headers=auth(user.id)).json()
    assert meta["sha256"] == row.sha256 and "storage_ref" not in meta
    r = client.get(f"{base}/{row.id}/content", headers=auth(user.id))
    assert r.content == b'{"plan": 1}' and r.headers["x-content-sha256"] == row.sha256
    assert r.headers["x-content-type-options"] == "nosniff"
    _blob(row).write_bytes(b"tampered!!!")
    r = client.get(f"{base}/{row.id}/content", headers=auth(user.id))
    assert (r.status_code, r.json()["code"]) == (409, "artifact_integrity_failed")


def test_api_is_tenant_isolated(client, db, project, other_user):
    row = _register(db, project)
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    for path in ("", f"/{row.id}", f"/{row.id}/content"):
        assert client.get(f"/v1/projects/{project.id}/artifacts{path}", headers=auth(other_user.id)).status_code == 403
    for path in (f"/{row.id}", f"/{row.id}/content"):
        r = client.get(f"/v1/projects/{project_b.id}/artifacts{path}", headers=auth(other_user.id))
        assert r.status_code == 404
