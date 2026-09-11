"""
The only place BoomEvent rows are constructed. Every call site funnels
through `emit()` so the secret-scrubbing guard below can never be bypassed.
"""
from typing import Optional

from sqlalchemy.orm import Session

from src.boom.models import BoomEvent, BoomRun, BoomStage


class EventType:
    RUN_CREATED = "RUN_CREATED"
    RUN_STARTED = "RUN_STARTED"
    PLAN_CREATED = "PLAN_CREATED"
    STAGE_QUEUED = "STAGE_QUEUED"
    STAGE_STARTED = "STAGE_STARTED"
    STAGE_SUCCEEDED = "STAGE_SUCCEEDED"
    STAGE_FAILED = "STAGE_FAILED"
    STAGE_RETRYING = "STAGE_RETRYING"
    STAGE_SKIPPED = "STAGE_SKIPPED"
    STAGE_RECOVERED = "STAGE_RECOVERED"
    RUN_CANCEL_REQUESTED = "RUN_CANCEL_REQUESTED"
    RUN_CANCELLED = "RUN_CANCELLED"
    RUN_SUCCEEDED = "RUN_SUCCEEDED"
    RUN_FAILED = "RUN_FAILED"


# Defensive guard, mirroring src/platform/services/audit.py's forbidden-key
# list — callers should never be passing these in the first place.
_FORBIDDEN_PAYLOAD_KEYS = {
    "password", "hashed_password", "secret", "secret_ref", "api_key",
    "token", "access_token", "refresh_token", "client_secret", "gemini_api_key",
}


def _sanitize(payload: dict) -> dict:
    safe = dict(payload or {})
    leaked = _FORBIDDEN_PAYLOAD_KEYS & safe.keys()
    if leaked:
        raise ValueError(f"Refusing to emit a Boom event containing forbidden keys: {sorted(leaked)}")
    return safe


def emit(
    db: Session, *, run: BoomRun, event_type: str,
    stage: Optional[BoomStage] = None, payload: Optional[dict] = None,
) -> BoomEvent:
    """
    Commits (not just flushes) so the event is durable the instant this
    returns. This matters: several call sites emit a terminal event
    (RUN_SUCCEEDED/RUN_FAILED/RUN_CANCELLED) as the very last write before
    returning control to the worker loop — a flush-only event sitting in
    an open transaction that nothing ever explicitly commits afterward
    would be silently rolled back and lost when the session later closes.
    commit() also flushes whatever state changes the caller already made
    on `run`/`stage` before calling emit(), so the event and the state
    transition it describes are always durably visible together.
    """
    event = BoomEvent(
        run_id=run.id,
        stage_id=stage.id if stage is not None else None,
        event_type=event_type,
        payload=_sanitize(payload or {}),
    )
    db.add(event)
    db.commit()
    return event
