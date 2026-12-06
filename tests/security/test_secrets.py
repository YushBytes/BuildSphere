"""
Platform secrets (Phase 12, ADR-020): lifecycle, scope, revocation, the Vault KV v2 adapter, fail-closed behaviour
and redaction. Values never reach the database, responses, audit records or error messages.
"""

import json
import uuid

import pytest
from sqlalchemy import select, text

from src.platform.models import AuditLog
from src.platform.secrets import service
from src.platform.secrets.models import PlatformSecret
from src.platform.secrets.stores import (
    DisabledSecretStore,
    MemorySecretStore,
    SecretStoreError,
    VaultKV2Store,
    set_store_for_tests,
)

from .conftest import API_KEY

VALUE = "s3cr3t-value-" + uuid.uuid4().hex


def auth(user_id: str) -> dict[str, str]:
    return {"X-API-Key": API_KEY, "X-User-Id": user_id}


@pytest.fixture()
def memory_store():
    MemorySecretStore.reset()
    store = MemorySecretStore()
    set_store_for_tests(store)
    yield store
    set_store_for_tests(None)
    MemorySecretStore.reset()


def _dump(db) -> str:
    """Every row of every table, as text: the value must appear nowhere in BuildSphere's database."""
    from sqlalchemy import inspect

    names = inspect(db.get_bind()).get_table_names()
    assert "platform_secrets" in names  # the dump really covers the schema on every dialect
    return json.dumps([[list(map(str, row)) for row in db.execute(text(f'SELECT * FROM "{n}"'))] for n in names])


def test_lifecycle_through_the_api(client, db, project, user, memory_store):
    base = f"/v1/projects/{project.id}/secrets"
    r = client.post(base, headers=auth(user.id), json={"name": "DEPLOY_TOKEN", "purpose": "deployment", "value": VALUE})
    assert r.status_code == 201 and VALUE not in r.text
    sid = r.json()["id"]
    assert r.json()["reference"] == f"secret:{sid}" and r.json()["version"] == 1 and r.json()["provider"] == "memory"
    assert VALUE not in client.get(base, headers=auth(user.id)).text
    assert (
        client.post(
            base, headers=auth(user.id), json={"name": "DEPLOY_TOKEN", "purpose": "deployment", "value": "x" * 8}
        ).status_code
        == 409
    )
    resolve = dict(
        organization_id=project.organization_id,
        project_id=project.id,
        environment_id=None,
        purpose="deployment",
        actor="test",
    )
    assert service.resolve(db, f"secret:{sid}", **resolve) == VALUE
    # rotation: a new current version; the previous one can no longer be read anywhere
    rotated = client.post(f"{base}/{sid}/rotate", headers=auth(user.id), json={"value": VALUE + "-v2"}).json()
    assert rotated["version"] == 2 and service.resolve(db, f"secret:{sid}", **resolve) == VALUE + "-v2"
    with pytest.raises(SecretStoreError):
        memory_store.get(f"buildsphere/{project.organization_id}/{sid}", 1)
    # revocation: permanent, at BuildSphere and in the store
    assert (
        client.post(f"{base}/{sid}/revoke", headers=auth(user.id), json={"reason": "leaked in a ticket"}).json()[
            "state"
        ]
        == "revoked"
    )
    with pytest.raises(service.SecretError) as exc:
        service.resolve(db, f"secret:{sid}", **resolve)
    assert exc.value.code == "SECRET_REVOKED"
    with pytest.raises(SecretStoreError):
        memory_store.get(f"buildsphere/{project.organization_id}/{sid}", 2)
    assert client.post(f"{base}/{sid}/rotate", headers=auth(user.id), json={"value": "new-value"}).status_code == 409
    assert client.delete(f"{base}/{sid}", headers=auth(user.id)).status_code == 204
    # nothing in the database, the audit trail or any response contains a value
    audit = db.execute(select(AuditLog).where(AuditLog.action.like("secret.%"))).scalars().all()
    assert {a.action for a in audit} >= {
        "secret.created",
        "secret.accessed",
        "secret.rotated",
        "secret.revoked",
        "secret.deleted",
    }
    assert VALUE not in _dump(db)


def test_resolution_is_scoped_to_organization_project_environment_and_purpose(
    db, project, user, organization, memory_store
):
    s = service.create(
        db,
        organization_id=organization.id,
        project_id=project.id,
        environment_id="env-1",
        name="TOKEN",
        purpose="deployment",
        value=VALUE,
        user_id=user.id,
    )
    ok = dict(
        organization_id=organization.id, project_id=project.id, environment_id="env-1", purpose="deployment", actor="t"
    )
    assert service.resolve(db, f"secret:{s.id}", **ok) == VALUE
    for change, code in (
        ({"organization_id": "other-org"}, "SECRET_NOT_FOUND"),
        ({"project_id": "other-project"}, "SECRET_SCOPE_MISMATCH"),
        ({"environment_id": "env-2"}, "SECRET_SCOPE_MISMATCH"),
        ({"purpose": "repository"}, "SECRET_PURPOSE_MISMATCH"),
    ):
        with pytest.raises(service.SecretError) as exc:
            service.resolve(db, f"secret:{s.id}", **{**ok, **change})
        assert exc.value.code == code
    with pytest.raises(service.SecretError):
        service.resolve(db, "vault:some/path", **ok)  # only managed references resolve


def test_only_admins_manage_secrets_and_values_are_write_only(
    client, db, project, user, other_user, organization, memory_store
):
    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations as orgs

    orgs.add_member(db, organization_id=organization.id, user_id=other_user.id, role=MembershipRole.MEMBER)
    db.commit()
    base = f"/v1/projects/{project.id}/secrets"
    assert client.get(base, headers=auth(other_user.id)).status_code == 403
    assert (
        client.post(
            base, headers=auth(other_user.id), json={"name": "X", "purpose": "other", "value": "v" * 8}
        ).status_code
        == 403
    )
    assert (
        client.post(
            base, headers=auth(user.id), json={"name": "X", "purpose": "other", "value": "v" * 8, "extra": 1}
        ).status_code
        == 422
    )


def test_without_a_provider_everything_fails_closed(client, db, project, user):
    set_store_for_tests(DisabledSecretStore())
    try:
        r = client.post(
            f"/v1/projects/{project.id}/secrets",
            headers=auth(user.id),
            json={"name": "TOKEN", "purpose": "deployment", "value": VALUE},
        )
        assert r.status_code == 503 and r.json()["code"] == "secret_provider_unavailable" and VALUE not in r.text
        assert db.execute(select(PlatformSecret)).first() is None
        info = client.get("/v1/secrets/provider", headers=auth(user.id)).json()
        assert info == {"provider": "disabled", "production_grade": False, "configured": False}
    finally:
        set_store_for_tests(None)


class RecordingVault:
    """A recording transport speaking the Vault KV v2 HTTP API (no network)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict, bytes | None]] = []
        self.data: dict[str, dict[int, str | None]] = {}

    def __call__(self, method, url, headers, body, timeout):  # noqa: ANN001
        self.calls.append((method, url, headers, body))
        path = url.split("/v1/secret/", 1)[1]
        kind, _, rest = path.partition("/")
        key, _, query = rest.partition("?")
        versions = self.data.setdefault(key, {})
        if kind == "data" and method == "POST":
            n = max(versions, default=0) + 1
            versions[n] = json.loads(body)["data"]["value"]
            return 200, json.dumps({"data": {"version": n}}).encode()
        if kind == "data" and method == "GET":
            v = int(query.split("=")[1])
            if versions.get(v) is None:
                return 404, b""
            return 200, json.dumps({"data": {"data": {"value": versions[v]}, "metadata": {"version": v}}}).encode()
        if kind == "destroy":
            for v in json.loads(body)["versions"]:
                versions[v] = None
            return 204, b""
        if kind == "metadata" and method == "DELETE":
            self.data.pop(key, None)
            return 204, b""
        return 400, b'{"errors":["unexpected"]}'


def test_the_vault_kv2_adapter_speaks_the_documented_api():
    vault = RecordingVault()
    store = VaultKV2Store(
        address="https://vault.internal:8200", token="hvs.test-token", namespace="team-a", transport=vault
    )
    v1 = store.put("buildsphere/org/s1", VALUE)
    v2 = store.put("buildsphere/org/s1", VALUE + "2")
    assert (v1.version, v2.version) == (1, 2) and store.get("buildsphere/org/s1", 2) == VALUE + "2"
    store.disable_versions("buildsphere/org/s1", [1])
    with pytest.raises(SecretStoreError) as exc:
        store.get("buildsphere/org/s1", 1)
    assert exc.value.code == "SECRET_NOT_FOUND"
    store.destroy("buildsphere/org/s1")
    method, url, headers, _ = vault.calls[0]
    assert (method, url) == ("POST", "https://vault.internal:8200/v1/secret/data/buildsphere/org/s1")
    assert headers["X-Vault-Token"] == "hvs.test-token" and headers["X-Vault-Namespace"] == "team-a"
    assert ("PUT", "https://vault.internal:8200/v1/secret/destroy/buildsphere/org/s1") in [
        (c[0], c[1]) for c in vault.calls
    ]


def test_vault_errors_never_echo_provider_bodies_or_tokens():
    def denied(method, url, headers, body, timeout):  # noqa: ANN001
        return 403, b'{"errors":["permission denied for token hvs.test-token"]}'

    store = VaultKV2Store(address="https://vault.internal:8200", token="hvs.test-token", transport=denied)
    with pytest.raises(SecretStoreError) as exc:
        store.get("buildsphere/org/s1", 1)
    assert exc.value.code == "SECRET_PROVIDER_DENIED" and "hvs" not in str(exc.value)
    with pytest.raises(SecretStoreError):
        VaultKV2Store(address="https://v", token="t", transport=denied).get("../escape", 1)
    from src.platform.secrets.stores import urllib_transport

    with pytest.raises(SecretStoreError) as insecure:
        urllib_transport("GET", "http://vault.internal:8200/v1/secret/data/x", {}, None, 1)
    assert insecure.value.code == "INSECURE_PROVIDER"


def test_redaction_removes_values_and_their_encodings():
    import base64

    text_in = f"token={VALUE} b64={base64.b64encode(VALUE.encode()).decode()} other=fine"
    out = service.redact(text_in, [VALUE])
    assert VALUE not in out and base64.b64encode(VALUE.encode()).decode() not in out and "other=fine" in out
