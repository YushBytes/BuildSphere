"""
Sanitization for anything the runtime persists or shows (actions, observations,
events, results): secret-like keys are redacted, configured secret values are
masked wherever they appear, and payloads are size-bounded.
"""

import hashlib
import json
from typing import Any

from src.boom.engine.service import FORBIDDEN_PAYLOAD_KEYS
from src.config import get_settings

MAX_STORED_BYTES = 16 * 1024
_EXTRA_KEYS = frozenset({"api_key", "apikey", "secret", "token", "access_token", "authorization", "credentials"})


def _secret_values() -> list[str]:
    s = get_settings()
    values = [s.gemini_api_key, s.api_key, s.database_url]
    return [v for v in values if v and len(v) >= 8]


def _scrub(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            key = str(k).lower()
            out[str(k)] = "[redacted]" if key in FORBIDDEN_PAYLOAD_KEYS or key in _EXTRA_KEYS else _scrub(v, secrets)
        return out
    if isinstance(value, list):
        return [_scrub(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret in value:
                value = value.replace(secret, "[redacted]")
        return value
    return value


def sanitize(value: Any, *, max_bytes: int = MAX_STORED_BYTES) -> Any:
    clean = _scrub(json.loads(json.dumps(value, default=str)), _secret_values())
    encoded = json.dumps(clean, sort_keys=True, default=str)
    if len(encoded.encode("utf-8")) > max_bytes:
        return {
            "truncated": True,
            "sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
            "bytes": len(encoded.encode("utf-8")),
        }
    return clean


def sha256_json(value: Any) -> str:
    from src.intelligence.contracts import sha256_hex

    return sha256_hex(value)
