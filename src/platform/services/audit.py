"""
Reusable audit logging service.

Every service that mutates platform state should call `record()` in the
same transaction as the mutation. `metadata` must never contain a secret —
see the docstring on `record()`.
"""
from typing import Optional

from sqlalchemy.orm import Session

from src.platform.models import AuditLog
from src.platform.repositories import audit_logs

# Fields that must never appear in audit metadata, as a defensive guard —
# callers should not be passing these in the first place.
_FORBIDDEN_METADATA_KEYS = {
    "password", "hashed_password", "secret", "secret_ref", "api_key",
    "token", "access_token", "refresh_token", "client_secret",
}


def record(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str,
    organization_id: Optional[str] = None,
    user_id: Optional[str] = None,
    project_id: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> AuditLog:
    safe_metadata = dict(metadata or {})
    leaked = _FORBIDDEN_METADATA_KEYS & safe_metadata.keys()
    if leaked:
        raise ValueError(f"Refusing to audit-log forbidden keys: {sorted(leaked)}")

    return audit_logs.create(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        organization_id=organization_id,
        user_id=user_id,
        project_id=project_id,
        metadata=safe_metadata,
    )
