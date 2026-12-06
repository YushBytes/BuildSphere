"""
GitHub App repository credentials (Phase 12, ADR-021).

A GitHub App is the least-privilege way for BuildSphere to write to repositories: the operator installs the App
only on the repositories it may touch, and BuildSphere mints a short-lived installation token for ONE repository
with ONLY `contents: write` and `metadata: read`, used for one delivery operation and revoked afterwards.

- The App's private key is read from the secret store at the moment of use (`GITHUB_APP_PRIVATE_KEY_REF`,
  `store:<path>`); it is never stored by BuildSphere, logged, or sent anywhere except as a signature.
- App JWTs: RS256 via PyJWT, `iss` = app id, issued 60 s in the past (clock drift), valid 9 minutes (GitHub's
  maximum is 10).
- Credential references on repository connections look like `github-app:<installation id>`.
- No live GitHub App has been exercised by this project: the adapter is verified with a recording transport
  (tests/providers) and reports itself as not live-verified.
"""

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import jwt

from .github import API, Transport, urllib_transport
from .providers import ProviderError

REFERENCE = re.compile(r"^github-app:([0-9]{1,20})$")


@dataclass(frozen=True)
class InstallationToken:
    token: str
    expires_at: str
    repositories: tuple[str, ...]
    permissions: dict[str, str]


class GitHubAppCredentials:
    PERMISSIONS = {"contents": "write", "metadata": "read"}

    def __init__(
        self,
        *,
        app_id: str,
        private_key_pem: str,
        transport: Transport = urllib_transport,
        clock=time.time,
        timeout: float = 20.0,
    ):  # noqa: ANN001
        if not re.fullmatch(r"[0-9]{1,20}", app_id or ""):
            raise ProviderError("INVALID_CONFIGURATION", "GITHUB_APP_ID must be the numeric App id.")
        if "PRIVATE KEY" not in (private_key_pem or ""):
            raise ProviderError("INVALID_CONFIGURATION", "The GitHub App private key is not a PEM private key.")
        self.app_id, self._key, self.transport, self.clock, self.timeout = (
            app_id,
            private_key_pem,
            transport,
            clock,
            timeout,
        )

    def app_jwt(self) -> str:
        now = int(self.clock())
        return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": self.app_id}, self._key, algorithm="RS256")

    def _call(self, method: str, path: str, token: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "BuildSphere",
        }
        data = json.dumps(body).encode() if body is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        status, _, raw = self.transport(method, API + path, headers, data, self.timeout)
        try:
            doc = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            doc = None
        return status, doc

    def installation_token(self, installation_id: str, *, repository: str) -> InstallationToken:
        """A token for exactly one repository with contents:write + metadata:read (nothing else)."""
        if not re.fullmatch(r"[0-9]{1,20}", installation_id) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", repository):
            raise ProviderError("INVALID_SECRET_REFERENCE", "Invalid installation or repository.")
        status, doc = self._call(
            "POST",
            f"/app/installations/{installation_id}/access_tokens",
            self.app_jwt(),
            {"repositories": [repository], "permissions": self.PERMISSIONS},
        )
        if status in (401, 403, 404):
            raise ProviderError("CREDENTIAL_REJECTED", "GitHub refused the App credentials or the installation.")
        if status >= 400 or not isinstance(doc, dict) or not isinstance(doc.get("token"), str):
            raise ProviderError(
                "PROVIDER_ERROR", f"GitHub could not issue an installation token ({status}).", retryable=status >= 500
            )
        granted = doc.get("permissions") or {}
        extra = {k: v for k, v in granted.items() if self.PERMISSIONS.get(k) != v}
        repos = tuple(r.get("name", "") for r in doc.get("repositories") or [] if isinstance(r, dict))
        if extra or (repos and repos != (repository,)):
            # GitHub granted more than requested: refuse to use it and revoke it immediately.
            self.revoke(doc["token"])
            raise ProviderError("CREDENTIAL_OVERSCOPED", "The installation token was broader than requested; revoked.")
        return InstallationToken(doc["token"], str(doc.get("expires_at", "")), repos or (repository,), dict(granted))

    def revoke(self, token: str) -> bool:
        status, _ = self._call("DELETE", "/installation/token", token)
        return status == 204


def load_app_credentials() -> GitHubAppCredentials:
    """Builds credentials from configuration; fails closed when the App or the secret store is not configured."""
    from src.config import get_settings
    from src.platform.secrets.stores import SecretStoreError, get_store

    s = get_settings()
    if not s.github_app_id or not s.github_app_private_key_ref.startswith("store:"):
        raise ProviderError(
            "PROVIDER_UNAVAILABLE", "No GitHub App is configured (GITHUB_APP_ID, GITHUB_APP_PRIVATE_KEY_REF)."
        )
    path, _, version = s.github_app_private_key_ref[len("store:") :].partition("#")
    try:
        key = get_store().get(path, int(version or "1"))
    except (SecretStoreError, ValueError):
        raise ProviderError("SECRET_PROVIDER_UNAVAILABLE", "The GitHub App private key could not be read.") from None
    return GitHubAppCredentials(app_id=s.github_app_id, private_key_pem=key)
