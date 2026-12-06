"""
Secret lifecycle and scoped resolution (Phase 12, ADR-020).

- create: the value goes to the store; the database keeps a reference (path, version) and metadata.
- rotate: a new version becomes current; the previous one is superseded and disabled in the store, so it can
  no longer be resolved.
- revoke: every version is disabled (destroyed) in the store and the secret can never be resolved again.
- delete: the store forgets the secret entirely and the metadata is marked deleted (history kept for audit).
- resolve: only for code acting in the secret's exact organization, project and environment (when set), only
  while active, only at the current version. Every resolution is counted and audited (never with the value).

Values are returned for immediate use only. `redact()` removes known values from any text before it is logged,
stored or returned (exceptions from providers never include values in the first place).
"""

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.platform.services import audit

from .models import SECRET_PURPOSES, PlatformSecret, PlatformSecretVersion
from .stores import SecretStoreError, get_store

_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,79}$")
REFERENCE = re.compile(r"^secret:([0-9a-f-]{36})$")


class SecretError(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _now() -> datetime:
    return datetime.now(UTC)


def scope_key(organization_id: str, project_id: str | None, environment_id: str | None) -> str:
    return f"{organization_id}/{project_id or '*'}/{environment_id or '*'}"


def _audit(db: Session, s: PlatformSecret, action: str, user_id: str | None, **extra: object) -> None:
    audit.record(
        db,
        action=f"secret.{action}",
        resource_type="platform_secret",
        resource_id=s.id,
        organization_id=s.organization_id,
        project_id=s.project_id,
        user_id=user_id,
        metadata={"name": s.name, "version": s.current_version, "provider": s.provider, **extra},
    )


def _store_error(exc: SecretStoreError) -> SecretError:
    return SecretError(exc.code, exc.message, 503 if exc.code.startswith("SECRET_PROVIDER") else 422)


def create(
    db: Session,
    *,
    organization_id: str,
    project_id: str | None,
    environment_id: str | None,
    name: str,
    purpose: str,
    value: str,
    user_id: str,
) -> PlatformSecret:
    if not _NAME.match(name or ""):
        raise SecretError("INVALID_SECRET_NAME", "Secret names are UPPER_SNAKE_CASE (max 80).")
    if purpose not in SECRET_PURPOSES:
        raise SecretError("INVALID_PURPOSE", f"purpose must be one of {SECRET_PURPOSES}.")
    key = scope_key(organization_id, project_id, environment_id)
    if db.execute(
        select(PlatformSecret.id).where(
            PlatformSecret.scope_key == key, PlatformSecret.name == name, PlatformSecret.state != "deleted"
        )
    ).first():
        raise SecretError(
            "SECRET_EXISTS", "A secret with this name already exists in this scope; rotate it instead.", 409
        )
    store = get_store()
    secret_id = str(uuid.uuid4())
    path = f"buildsphere/{organization_id}/{secret_id}"
    try:
        stored = store.put(path, value)
    except SecretStoreError as exc:
        raise _store_error(exc) from None
    s = PlatformSecret(
        id=secret_id,
        organization_id=organization_id,
        project_id=project_id,
        environment_id=environment_id,
        scope_key=key,
        name=name,
        purpose=purpose,
        provider=store.name,
        path=path,
        current_version=stored.version,
        state="active",
        created_by=user_id,
        access_count=0,
    )
    db.add(s)
    db.add(
        PlatformSecretVersion(
            secret_id=s.id, version=stored.version, state="current", created_at=_now(), created_by=user_id
        )
    )
    db.flush()
    _audit(db, s, "created", user_id, purpose=purpose)
    db.commit()
    return s


def _active(db: Session, secret_id: str, organization_id: str, project_id: str | None) -> PlatformSecret:
    s = db.get(PlatformSecret, secret_id)
    if s is None or s.organization_id != organization_id or s.project_id != project_id or s.state == "deleted":
        raise SecretError("SECRET_NOT_FOUND", "Secret not found.", 404)
    return s


def rotate(
    db: Session, secret_id: str, *, organization_id: str, project_id: str | None, value: str, user_id: str
) -> PlatformSecret:
    s = _active(db, secret_id, organization_id, project_id)
    if s.state != "active":
        raise SecretError("SECRET_REVOKED", "A revoked secret cannot be rotated; create a new one.", 409)
    store = get_store()
    if store.name != s.provider:
        raise SecretError("SECRET_PROVIDER_MISMATCH", "The secret belongs to a provider that is not configured.", 503)
    previous = s.current_version
    try:
        stored = store.put(s.path, value)
        store.disable_versions(s.path, [previous])
    except SecretStoreError as exc:
        raise _store_error(exc) from None
    db.execute(
        update(PlatformSecretVersion)
        .where(PlatformSecretVersion.secret_id == s.id, PlatformSecretVersion.state == "current")
        .values(state="superseded")
    )
    db.add(
        PlatformSecretVersion(
            secret_id=s.id, version=stored.version, state="current", created_at=_now(), created_by=user_id
        )
    )
    s.current_version, s.rotated_at = stored.version, _now()
    _audit(db, s, "rotated", user_id, previous_version=previous)
    db.commit()
    return s


def revoke(
    db: Session, secret_id: str, *, organization_id: str, project_id: str | None, user_id: str, reason: str
) -> PlatformSecret:
    s = _active(db, secret_id, organization_id, project_id)
    if s.state == "revoked":
        return s
    versions = [
        v.version
        for v in db.execute(select(PlatformSecretVersion).where(PlatformSecretVersion.secret_id == s.id)).scalars()
    ]
    # Mark revoked FIRST: even if the store call fails, BuildSphere will never resolve this secret again.
    s.state, s.revoked_at = "revoked", _now()
    db.execute(update(PlatformSecretVersion).where(PlatformSecretVersion.secret_id == s.id).values(state="revoked"))
    _audit(db, s, "revoked", user_id, reason=reason[:200])
    db.commit()
    store = get_store()
    if store.name == s.provider:
        try:
            store.disable_versions(s.path, versions)
        except SecretStoreError as exc:
            raise SecretError(
                exc.code,
                "Revoked in BuildSphere, but the provider could not destroy the versions; "
                "retry or destroy them in the provider.",
                502,
            ) from None
    return s


def delete(db: Session, secret_id: str, *, organization_id: str, project_id: str | None, user_id: str) -> None:
    s = _active(db, secret_id, organization_id, project_id)
    s.state, s.deleted_at = "deleted", _now()
    if s.revoked_at is None:
        s.revoked_at = s.deleted_at
    _audit(db, s, "deleted", user_id)
    db.commit()
    store = get_store()
    if store.name == s.provider:
        try:
            store.destroy(s.path)
        except SecretStoreError as exc:
            raise SecretError(
                exc.code, "Deleted in BuildSphere, but the provider could not forget it; retry.", 502
            ) from None


def resolve(
    db: Session,
    reference: str,
    *,
    organization_id: str,
    project_id: str | None,
    environment_id: str | None,
    purpose: str,
    actor: str,
) -> str:
    """Returns the current value of `secret:<id>` for immediate use, or raises. Never logs the value."""
    m = REFERENCE.match(reference or "")
    if not m:
        raise SecretError("INVALID_SECRET_REFERENCE", "Managed secret references look like secret:<id>.")
    s = db.get(PlatformSecret, m.group(1))
    if s is None or s.organization_id != organization_id:
        raise SecretError("SECRET_NOT_FOUND", "Secret not found.", 404)
    if s.project_id is not None and s.project_id != project_id:
        raise SecretError("SECRET_SCOPE_MISMATCH", "The secret belongs to another project.", 403)
    if s.environment_id is not None and s.environment_id != environment_id:
        raise SecretError("SECRET_SCOPE_MISMATCH", "The secret belongs to another environment.", 403)
    if s.purpose not in (purpose, "other"):
        raise SecretError("SECRET_PURPOSE_MISMATCH", f"The secret is for {s.purpose}, not {purpose}.", 403)
    if s.state != "active":
        raise SecretError("SECRET_REVOKED", "The secret was revoked and can never be used again.", 403)
    store = get_store()
    if store.name != s.provider:
        raise SecretError("SECRET_PROVIDER_UNAVAILABLE", "The secret's provider is not configured (fail closed).", 503)
    try:
        value = store.get(s.path, s.current_version)
    except SecretStoreError as exc:
        raise _store_error(exc) from None
    db.execute(
        update(PlatformSecret)
        .where(PlatformSecret.id == s.id)
        .values(access_count=PlatformSecret.access_count + 1, last_accessed_at=_now())
    )
    _audit(db, s, "accessed", None, purpose=purpose, actor=actor[:80])
    db.commit()
    return value


def view(s: PlatformSecret) -> dict:
    def iso(v: datetime | None) -> str | None:
        return v.isoformat() if v else None

    return {
        "id": s.id,
        "reference": f"secret:{s.id}",
        "name": s.name,
        "purpose": s.purpose,
        "provider": s.provider,
        "project_id": s.project_id,
        "environment_id": s.environment_id,
        "version": s.current_version,
        "state": s.state,
        "created_at": iso(s.created_at),
        "rotated_at": iso(s.rotated_at),
        "revoked_at": iso(s.revoked_at),
        "last_accessed_at": iso(s.last_accessed_at),
        "access_count": s.access_count,
    }


def redact(text: str, values: list[str]) -> str:
    """Replaces every known secret value (and its common encodings) in text with [REDACTED]."""
    import base64

    for v in sorted({x for x in values if x and len(x) >= 4}, key=len, reverse=True):
        for form in (v, base64.b64encode(v.encode()).decode()):
            text = text.replace(form, "[REDACTED]")
    return text
