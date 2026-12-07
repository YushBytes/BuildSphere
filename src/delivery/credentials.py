"""
Credential and secret boundary (Phase 9, ADR-018; managed secrets in ADR-020).

This module handles legacy environment references. Managed `secret:<id>` references are resolved by the Delivery
workflow through `src.platform.secrets`; the configured platform store can be Vault KV v2. Do not confuse the
legacy `DELIVERY_SECRET_PROVIDER` setting with the managed platform secret store:

- `disabled` (default): legacy env-reference resolution fails closed.
- `dev_env` (development/test only, refused when ENVIRONMENT=production): resolves
  `env:BUILDSPHERE_DEV_SECRET_<NAME>` from the process environment. The prefix is mandatory.
- A `vault:<path>` declaration in this legacy provider is not a Vault adapter and does not resolve. Configure
  `SECRET_PROVIDER=vault` and use managed secret references for secret-backed delivery.

Resolved values are returned to the caller for immediate use only: they are never
persisted, logged, emitted, reported or placed into LLM context.
"""

import os
import re

from src.config import get_settings

from .providers import ProviderError

DEV_PREFIX = "BUILDSPHERE_DEV_SECRET_"
_LOCATOR = re.compile(r"^env:(BUILDSPHERE_DEV_SECRET_[A-Z0-9_]{1,80})$")


class DisabledSecretProvider:
    name = "disabled"

    def resolve(self, locator: str) -> str:
        raise ProviderError(
            "SECRET_PROVIDER_UNAVAILABLE",
            "No legacy environment credential provider is configured; operations "
            "that need this credential reference are unavailable.",
        )


class DevEnvSecretProvider:
    name = "dev_env"

    def resolve(self, locator: str) -> str:
        m = _LOCATOR.match(locator or "")
        if not m:
            raise ProviderError("INVALID_SECRET_REFERENCE", f"Development references must be env:{DEV_PREFIX}<NAME>.")
        value = os.environ.get(m.group(1))
        if not value:
            raise ProviderError("SECRET_NOT_FOUND", "The referenced development secret is not set.")
        return value


def get_secret_provider() -> DisabledSecretProvider | DevEnvSecretProvider:
    s = get_settings()
    if s.delivery_secret_provider == "dev_env" and not s.is_production:
        return DevEnvSecretProvider()
    return DisabledSecretProvider()


def validate_locator(provider: str, locator: str) -> None:
    if provider == "managed" and not re.fullmatch(r"secret:[0-9a-f-]{36}", locator or ""):
        raise ProviderError("INVALID_SECRET_REFERENCE", "Managed references look like secret:<id>.")
    if provider == "dev_env" and not _LOCATOR.match(locator):
        raise ProviderError("INVALID_SECRET_REFERENCE", f"Development references must be env:{DEV_PREFIX}<NAME>.")
    if provider == "vault":
        # Accepted as a declaration only: resolution fails closed until a vault provider exists.
        if not re.fullmatch(r"vault:[A-Za-z0-9/_.-]{1,190}", locator):
            raise ProviderError("INVALID_SECRET_REFERENCE", "Vault references must look like vault:<path>.")
