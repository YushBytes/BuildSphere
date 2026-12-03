"""
Versioned canonical JSON serialization and hashing (`bs-json-c14n/1`).

Rules:
1. Input is JSON-compatible data (use `model_dump(mode="json")` for models).
2. Every string (keys and values) is Unicode-normalized to NFC.
3. Objects are serialized with keys sorted by code point; no insignificant
   whitespace (separators "," and ":"); non-ASCII characters are emitted
   as-is (no \\u escapes); NaN and Infinity are rejected.
4. The UTF-8 bytes of that text are hashed with SHA-256 (lowercase hex).

Any change to these rules is a new canonicalization version; stored hashes
record the version they were computed with, so old hashes stay verifiable.
"""

import hashlib
import json
import unicodedata
from typing import Any

CANONICALIZATION = "bs-json-c14n/1"


def _nfc(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {unicodedata.normalize("NFC", str(k)): _nfc(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_nfc(v) for v in value]
    if value is None or isinstance(value, bool | int | float):
        return value
    raise TypeError(f"not JSON-compatible: {type(value).__name__}")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(_nfc(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode(
        "utf-8"
    )


def sha256_hex(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()
