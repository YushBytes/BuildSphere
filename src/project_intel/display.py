"""Redact detected credentials from newly derived display metadata, preserving source bytes."""

from typing import Any

from src.quality.secrets import redact


def safe_display(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [safe_display(item) for item in value]
    if isinstance(value, dict):
        return {redact(key) if isinstance(key, str) else key: safe_display(item) for key, item in value.items()}
    return value
