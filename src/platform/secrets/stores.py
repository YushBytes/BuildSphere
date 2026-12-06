"""
Secret stores (Phase 12, ADR-020): where secret VALUES live. BuildSphere never stores a value in its own
database; it keeps references and metadata (src/platform/secrets/models.py) and asks a store at the moment of use.

- `disabled` (default): every operation fails closed with SECRET_PROVIDER_UNAVAILABLE.
- `memory`: process memory, for deterministic tests only. Refused at startup when ENVIRONMENT=production and
  labelled `production_grade = False` everywhere it is reported.
- `vault`: HashiCorp Vault KV version 2 over its documented HTTP API (`/v1/<mount>/data|metadata|delete|destroy`).
  Values are encrypted and versioned by Vault; BuildSphere implements no cryptography of its own. HTTPS only, no
  redirects, bounded responses; the Vault token comes from the environment (a bootstrap secret) and is never
  logged. Vault error bodies are never propagated (they can echo request data).
"""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

MAX_SECRET_BYTES = 64 * 1024
_MAX_RESPONSE = 256 * 1024
Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class SecretStoreError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message[:300], retryable


@dataclass(frozen=True)
class StoredVersion:
    version: int


class SecretStore(Protocol):
    name: str
    production_grade: bool

    def put(self, path: str, value: str) -> StoredVersion: ...

    def get(self, path: str, version: int) -> str: ...

    def disable_versions(self, path: str, versions: list[int]) -> None: ...

    def destroy(self, path: str) -> None: ...


def _check_value(value: str) -> None:
    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > MAX_SECRET_BYTES:
        raise SecretStoreError("INVALID_SECRET_VALUE", f"A secret value must be 1..{MAX_SECRET_BYTES} bytes.")


class DisabledSecretStore:
    name = "disabled"
    production_grade = False

    def _refuse(self) -> SecretStoreError:
        return SecretStoreError(
            "SECRET_PROVIDER_UNAVAILABLE",
            "No secret provider is configured; operations that need secrets are unavailable (fail closed).",
        )

    def put(self, path: str, value: str) -> StoredVersion:
        raise self._refuse()

    def get(self, path: str, version: int) -> str:
        raise self._refuse()

    def disable_versions(self, path: str, versions: list[int]) -> None:
        raise self._refuse()

    def destroy(self, path: str) -> None:
        raise self._refuse()


class MemorySecretStore:
    """TESTS ONLY. Not persistent, not encrypted, refused in production."""

    name = "memory"
    production_grade = False
    _data: dict[str, dict[int, str | None]] = {}
    _lock = threading.Lock()

    def put(self, path: str, value: str) -> StoredVersion:
        _check_value(value)
        with self._lock:
            versions = self._data.setdefault(path, {})
            n = max(versions, default=0) + 1
            versions[n] = value
            return StoredVersion(n)

    def get(self, path: str, version: int) -> str:
        with self._lock:
            value = self._data.get(path, {}).get(version)
        if value is None:
            raise SecretStoreError("SECRET_NOT_FOUND", "The secret version does not exist or was revoked.")
        return value

    def disable_versions(self, path: str, versions: list[int]) -> None:
        with self._lock:
            for v in versions:
                if v in self._data.get(path, {}):
                    self._data[path][v] = None

    def destroy(self, path: str) -> None:
        with self._lock:
            self._data.pop(path, None)

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._data.clear()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        return None


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    if not url.startswith("https://"):
        raise SecretStoreError("INSECURE_PROVIDER", "The secret provider must be reached over HTTPS.")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=timeout) as r:
            return r.status, r.read(_MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, b""  # the body is discarded on purpose
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SecretStoreError(
            "SECRET_PROVIDER_UNREACHABLE", "The secret provider could not be reached.", retryable=True
        ) from None


class VaultKV2Store:
    name = "vault"
    production_grade = True

    def __init__(
        self,
        *,
        address: str,
        token: str,
        mount: str = "secret",
        namespace: str = "",
        transport: Transport = urllib_transport,
        timeout: float = 10.0,
    ):
        if not address or not token:
            raise SecretStoreError("SECRET_PROVIDER_UNAVAILABLE", "Vault is not configured (VAULT_ADDR, VAULT_TOKEN).")
        if not mount.replace("-", "").replace("_", "").isalnum():
            raise SecretStoreError("INVALID_CONFIGURATION", "VAULT_KV_MOUNT must be a simple mount name.")
        self.address, self._token, self.mount, self.namespace = address.rstrip("/"), token, mount, namespace
        self.transport, self.timeout = transport, timeout

    def _url(self, kind: str, path: str, query: dict[str, str] | None = None) -> str:
        if not path or ".." in path or path.startswith("/"):
            raise SecretStoreError("INVALID_SECRET_PATH", "Invalid secret path.")
        url = f"{self.address}/v1/{self.mount}/{kind}/{urllib.parse.quote(path, safe='/')}"
        return url + ("?" + urllib.parse.urlencode(query) if query else "")

    def _call(self, method: str, url: str, body: dict | None = None) -> dict:
        headers = {"X-Vault-Token": self._token, "Accept": "application/json"}
        if self.namespace:
            headers["X-Vault-Namespace"] = self.namespace
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        status, raw = self.transport(method, url, headers, data, self.timeout)
        if status == 404:
            raise SecretStoreError("SECRET_NOT_FOUND", "The secret version does not exist or was revoked.")
        if status in (401, 403):
            raise SecretStoreError("SECRET_PROVIDER_DENIED", "The secret provider refused BuildSphere's credentials.")
        if status >= 400:
            raise SecretStoreError(
                "SECRET_PROVIDER_ERROR", f"The secret provider failed ({status}).", retryable=status >= 500
            )
        if not raw or status == 204:
            return {}
        if len(raw) > _MAX_RESPONSE:
            raise SecretStoreError("SECRET_PROVIDER_ERROR", "The secret provider response is too large.")
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError:
            raise SecretStoreError(
                "SECRET_PROVIDER_ERROR", "The secret provider returned an invalid response."
            ) from None
        return doc if isinstance(doc, dict) else {}

    def put(self, path: str, value: str) -> StoredVersion:
        _check_value(value)
        doc = self._call("POST", self._url("data", path), {"data": {"value": value}})
        version = (doc.get("data") or {}).get("version")
        if not isinstance(version, int):
            raise SecretStoreError("SECRET_PROVIDER_ERROR", "The secret provider did not report a version.")
        return StoredVersion(version)

    def get(self, path: str, version: int) -> str:
        doc = self._call("GET", self._url("data", path, {"version": str(version)}))
        data = doc.get("data") or {}
        meta = data.get("metadata") or {}
        if meta.get("destroyed") or meta.get("deletion_time"):
            raise SecretStoreError("SECRET_NOT_FOUND", "The secret version was revoked.")
        value = (data.get("data") or {}).get("value")
        if not isinstance(value, str):
            raise SecretStoreError("SECRET_NOT_FOUND", "The secret version has no value.")
        return value

    def disable_versions(self, path: str, versions: list[int]) -> None:
        if versions:
            # destroy: permanent removal of these versions' data (revocation must not be undoable by an un-delete)
            self._call("PUT", self._url("destroy", path), {"versions": versions})

    def destroy(self, path: str) -> None:
        self._call("DELETE", self._url("metadata", path))


_override: SecretStore | None = None


def set_store_for_tests(store: SecretStore | None) -> None:
    global _override
    _override = store


def get_store() -> SecretStore:
    if _override is not None:
        return _override
    from src.config import get_settings

    s = get_settings()
    if s.secret_provider == "vault":
        return VaultKV2Store(
            address=s.vault_address, token=s.vault_token, mount=s.vault_mount, namespace=s.vault_namespace
        )
    if s.secret_provider == "memory" and not s.is_production:
        return MemorySecretStore()
    return DisabledSecretStore()
