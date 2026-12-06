"""
Managed secrets in a real deployment (Phase 12, ADR-020): a platform secret referenced by an environment reaches
the deployment provider and nothing else. The value is absent from responses, events, reports, logs, sandbox jobs
and the database; a revoked secret can never be used again; a reference to another project's secret is refused.
"""

import json
import logging
import uuid

import pytest
from sqlalchemy import inspect, text

from src.delivery.fakes import FakeDeploymentProvider
from src.platform.secrets import service as secrets
from src.platform.secrets.stores import MemorySecretStore, set_store_for_tests

from .conftest import auth, base, deploy, pushed_case, released, target_env

VALUE = "deploy-token-" + uuid.uuid4().hex


@pytest.fixture()
def memory_store():
    MemorySecretStore.reset()
    set_store_for_tests(MemorySecretStore())
    yield
    set_store_for_tests(None)
    MemorySecretStore.reset()


def _everything(db) -> str:
    names = inspect(db.get_bind()).get_table_names()
    return json.dumps([[list(map(str, r)) for r in db.execute(text(f'SELECT * FROM "{n}"'))] for n in names])


def _ref(client, project, user, env_id, secret_id, name="API_TOKEN"):
    return client.post(
        f"{base(project)}/secret-refs",
        headers=auth(user.id),
        json={"name": name, "environment_id": env_id, "provider": "managed", "locator": f"secret:{secret_id}"},
    )


def test_a_managed_secret_reaches_only_the_deployment_provider(
    client, db, project, user, delivery, memory_store, caplog
):
    caplog.set_level(logging.DEBUG)
    _, case = pushed_case(client, db, project, user)
    rel = released(client, project, user, case)
    env = target_env(client, project, user, target="fake-dev", env="dev")["environment"]
    s = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=env["id"],
        name="API_TOKEN",
        purpose="deployment",
        value=VALUE,
        user_id=user.id,
    )
    r = _ref(client, project, user, env["id"], s.id)
    assert r.status_code == 201, r.text
    d = deploy(client, project, user, case["id"], rel["id"], env["id"]).json()
    assert d["state"] == "succeeded", d
    # The provider received it (it records names only), and every other surface is clean.
    target_id = client.get(f"{base(project)}/environments", headers=auth(user.id)).json()["items"][0]["target_id"]
    recorded = json.loads(FakeDeploymentProvider()._path({"id": target_id}).read_text(encoding="utf-8"))
    assert [x["secret_names"] for x in recorded["deployments"].values()] == [["API_TOKEN"]]  # names only
    report = client.get(f"{base(project)}/cases/{case['id']}/report", headers=auth(user.id)).text
    events = client.get(f"{base(project)}/cases/{case['id']}/events", headers=auth(user.id)).text
    deployments = client.get(f"{base(project)}/deployments", headers=auth(user.id)).text
    jobs = client.get(f"/v1/projects/{project.id}/sandbox/executions?limit=200", headers=auth(user.id)).text
    for surface in (
        json.dumps(d),
        report,
        events,
        deployments,
        jobs,
        caplog.text,
        _everything(db),
        json.dumps(recorded),
    ):
        assert VALUE not in surface
    db.expire_all()
    assert db.get(type(s), s.id).access_count == 1  # exactly one resolution, audited


def test_a_revoked_secret_can_never_be_used_again(client, db, project, user, delivery, memory_store):
    _, case = pushed_case(client, db, project, user)
    rel = released(client, project, user, case)
    env = target_env(client, project, user, target="fake-dev", env="dev")["environment"]
    s = secrets.create(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=env["id"],
        name="API_TOKEN",
        purpose="deployment",
        value=VALUE,
        user_id=user.id,
    )
    assert _ref(client, project, user, env["id"], s.id).status_code == 201
    secrets.revoke(
        db, s.id, organization_id=project.organization_id, project_id=project.id, user_id=user.id, reason="rotated out"
    )
    d = deploy(client, project, user, case["id"], rel["id"], env["id"]).json()
    assert (
        d["state"] == "failed"
        and d["status_detail"]["code"] == "SECRET_REVOKED"
        and d["provider_deployment_id"] is None
    )
    assert _ref(client, project, user, env["id"], s.id, name="OTHER").json()["code"] == "secret_revoked"


def test_references_to_other_scopes_are_refused(client, db, project, user, organization, delivery, memory_store):
    from src.platform.repositories import projects as projects_repo

    other = projects_repo.create(db, organization_id=organization.id, name="Other", slug="other", description=None)
    db.commit()
    env = target_env(client, project, user, target="fake-dev", env="dev")["environment"]
    foreign = secrets.create(
        db,
        organization_id=organization.id,
        project_id=other.id,
        environment_id=None,
        name="TOKEN",
        purpose="deployment",
        value=VALUE,
        user_id=user.id,
    )
    wrong_purpose = secrets.create(
        db,
        organization_id=organization.id,
        project_id=project.id,
        environment_id=None,
        name="REPO_KEY",
        purpose="repository",
        value=VALUE,
        user_id=user.id,
    )
    assert _ref(client, project, user, env["id"], foreign.id).json()["code"] == "secret_not_found"
    assert (
        _ref(client, project, user, env["id"], wrong_purpose.id, name="B").json()["code"] == "secret_purpose_mismatch"
    )
    assert _ref(client, project, user, env["id"], "not-a-uuid", name="C").status_code == 422
