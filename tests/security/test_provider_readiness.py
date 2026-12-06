"""
Live-provider readiness (Phase 12, ADR-021): the GitHub App credential adapter and the deployment provider contract.

No live GitHub App or deployment platform is used. The GitHub App adapter is exercised against a recording
transport that speaks GitHub's documented endpoints; the contract suite runs against the deterministic fake
deployment provider, which reports itself as not live.
"""

import hashlib
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from src.delivery.fakes import FakeDeploymentProvider
from src.delivery.github_app import GitHubAppCredentials
from src.delivery.providers import ProviderError

from .conftest import LocalIdP


class RecordingGitHub:
    def __init__(self, *, grant: dict | None = None, status: int = 201):
        self.calls: list[tuple[str, str, dict, bytes | None]] = []
        self.grant, self.status = grant, status

    def __call__(self, method, url, headers, body, timeout):  # noqa: ANN001
        self.calls.append((method, url, headers, body))
        if url.endswith("/access_tokens"):
            req = json.loads(body)
            doc = self.grant or {
                "token": "ghs_installation_token",
                "expires_at": "2030-01-01T00:00:00Z",
                "permissions": req["permissions"],
                "repositories": [{"name": n} for n in req["repositories"]],
            }
            return self.status, {}, json.dumps(doc).encode()
        if url.endswith("/installation/token") and method == "DELETE":
            return 204, {}, b""
        return 404, {}, b"{}"


@pytest.fixture()
def key_pem():
    return LocalIdP(key=rsa.generate_private_key(public_exponent=65537, key_size=2048)).pem()


def test_installation_tokens_are_scoped_to_one_repository_with_contents_write_only(key_pem):
    gh = RecordingGitHub()
    creds = GitHubAppCredentials(app_id="12345", private_key_pem=key_pem, transport=gh, clock=lambda: 1_800_000_000)
    token = creds.installation_token("987", repository="service")
    method, url, headers, body = gh.calls[0]
    assert (method, url) == ("POST", "https://api.github.com/app/installations/987/access_tokens")
    assert json.loads(body) == {"repositories": ["service"], "permissions": {"contents": "write", "metadata": "read"}}
    app_jwt = headers["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(app_jwt, options={"verify_signature": False})
    assert claims == {"iat": 1_800_000_000 - 60, "exp": 1_800_000_000 + 540, "iss": "12345"}  # <= 10 minutes
    assert jwt.get_unverified_header(app_jwt)["alg"] == "RS256"
    assert token.token == "ghs_installation_token" and token.repositories == ("service",)
    assert creds.revoke(token.token) and gh.calls[-1][0] == "DELETE"


def test_an_overscoped_grant_is_refused_and_revoked(key_pem):
    gh = RecordingGitHub(
        grant={
            "token": "ghs_broad",
            "permissions": {"contents": "write", "administration": "write"},
            "repositories": [{"name": "service"}],
        }
    )
    creds = GitHubAppCredentials(app_id="12345", private_key_pem=key_pem, transport=gh)
    with pytest.raises(ProviderError) as exc:
        creds.installation_token("987", repository="service")
    assert exc.value.code == "CREDENTIAL_OVERSCOPED" and gh.calls[-1][0] == "DELETE"


@pytest.mark.parametrize(
    "status,code", [(401, "CREDENTIAL_REJECTED"), (404, "CREDENTIAL_REJECTED"), (502, "PROVIDER_ERROR")]
)
def test_github_failures_fail_closed_without_echoing_responses(key_pem, status, code):
    creds = GitHubAppCredentials(
        app_id="1",
        private_key_pem=key_pem,
        transport=RecordingGitHub(status=status, grant={"message": "Bad credentials for key ghs_leaky"}),
    )
    with pytest.raises(ProviderError) as exc:
        creds.installation_token("987", repository="service")
    assert exc.value.code == code and "ghs_leaky" not in str(exc.value)


def test_invalid_configuration_and_references_are_refused(key_pem, monkeypatch):
    with pytest.raises(ProviderError):
        GitHubAppCredentials(app_id="not-a-number", private_key_pem=key_pem)
    with pytest.raises(ProviderError):
        GitHubAppCredentials(app_id="1", private_key_pem="not a key")
    from src.delivery.github import repository_provider

    with pytest.raises(ProviderError) as exc:
        repository_provider("github", "github-app:987", repository="service")  # no App configured: fail closed
    assert exc.value.code == "PROVIDER_UNAVAILABLE"
    with pytest.raises(ProviderError):
        repository_provider("github", "github-app:../x", repository="service")


# ── deployment provider contract ────────────────────────────────────────────


@pytest.fixture()
def fake_target(sandbox_env):
    sandbox_env(DELIVERY_FAKE_PROVIDERS="true")
    return {"id": f"contract-{time.time_ns()}", "name": "contract", "provider": "fake", "config": {"fake": {}}}


def test_deployment_contract_idempotency_integrity_status_health_rollback(fake_target):
    p = FakeDeploymentProvider()
    artifact = b"release-artifact-bytes"
    sha = hashlib.sha256(artifact).hexdigest()
    kwargs = dict(artifact=artifact, artifact_sha256=sha, metadata={"release": "1.0.0"}, secrets={"TOKEN": "value-x"})
    first = p.submit(fake_target, idempotency_key="deploy:1", **kwargs)
    assert p.submit(fake_target, idempotency_key="deploy:1", **kwargs) == first  # retries never deploy twice
    second = p.submit(fake_target, idempotency_key="deploy:2", **kwargs)
    assert second != first
    status = p.status(fake_target, first)
    assert status.state == "ready" and status.artifact_sha256 == sha and "value-x" not in json.dumps(status.__dict__)
    assert p.health(fake_target, first).available is True
    rollback = p.rollback(fake_target, idempotency_key="rollback:1", to_deployment_id=first)
    assert p.rollback(fake_target, idempotency_key="rollback:1", to_deployment_id=first) == rollback
    with pytest.raises(ProviderError) as exc:
        p.submit(
            fake_target,
            idempotency_key="deploy:3",
            artifact=artifact,
            artifact_sha256="0" * 64,
            metadata={},
            secrets={},
        )
    assert exc.value.code == "ARTIFACT_MISMATCH"


def test_fake_providers_are_never_reported_as_live(client, user, project, sandbox_env):
    sandbox_env(DELIVERY_FAKE_PROVIDERS="true")
    caps = client.get(
        f"/v1/projects/{project.id}/delivery/capabilities", headers={"X-API-Key": "test-api-key", "X-User-Id": user.id}
    ).json()
    assert caps["live_deployment_providers"] == [] and caps["deployment_providers"]["fake"]["available"] is True
