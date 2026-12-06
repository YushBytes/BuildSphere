"""
Rate limiting (Phase 12).

Fixed one-minute windows counted in the shared platform database, so every API worker and instance sees the same
counts (an in-process limiter would be bypassed by load balancing across workers). One short transaction per
check: increment-or-insert the (key, window) row, read the count back.

Keys and where they are applied:

- `ip:<client>`        every request, in the ASGI middleware (`RATE_LIMIT_IP_PER_MINUTE`);
- `auth:<client>`      login, callback and logout routes (`RATE_LIMIT_AUTH_PER_MINUTE`);
- `user:<id>`          every authenticated request (`RATE_LIMIT_USER_PER_MINUTE`);
- `write:<id>`         authenticated non-GET requests (`RATE_LIMIT_WRITE_PER_MINUTE`);
- `org:<id>`           every request to an organization's projects (`RATE_LIMIT_ORG_PER_MINUTE`).

Exceeding a limit answers 429 with `Retry-After` (seconds to the next window) and a `rate_limited` code. If the
limiter's database is unavailable the request is refused with 503 (fail closed), not waved through.
Keys never contain raw tokens: clients behind an untrusted network are keyed by the socket peer address.
"""

import logging
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import DateTime, Integer, String, delete, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Mapped, Session, mapped_column

from src.config import get_settings
from src.platform.database.base import Base

logger = logging.getLogger("buildsphere.ratelimit")


class RateLimitWindow(Base):
    __tablename__ = "platform_rate_limits"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class RateLimited(Exception):
    def __init__(self, key_kind: str, retry_after: int):
        super().__init__(key_kind)
        self.key_kind, self.retry_after = key_kind, retry_after


class LimiterUnavailable(Exception):
    pass


def _window(now: datetime) -> datetime:
    return now.replace(second=0, microsecond=0)


def hit_many(db_factory, checks: list[tuple[str, int]], *, now: datetime | None = None) -> list[int]:  # noqa: ANN001
    """
    Counts one request against every (key, limit) in ONE transaction: one `UPDATE ... RETURNING count` per key (an
    insert, in a savepoint, the first time a key is seen in a window). Raises RateLimited for the first key above its
    limit. Returns the counts.
    """
    now = now or datetime.now(UTC)
    window = _window(now)
    db: Session = db_factory()
    counts: list[int] = []
    try:
        for key, _limit in checks:
            count = None
            for _ in range(3):
                count = db.execute(
                    update(RateLimitWindow)
                    .where(RateLimitWindow.key == key, RateLimitWindow.window_start == window)
                    .values(count=RateLimitWindow.count + 1)
                    .returning(RateLimitWindow.count)
                ).scalar_one_or_none()
                if count is not None:
                    break
                try:
                    with db.begin_nested():
                        db.add(RateLimitWindow(key=key, window_start=window, count=1))
                    count = 1
                    break
                except IntegrityError:
                    continue  # a concurrent request created the row first: increment it instead
            if count is None:
                raise LimiterUnavailable()
            counts.append(int(count))
        if random.random() < 0.01:  # noqa: S311 — housekeeping sampling, not security
            db.execute(delete(RateLimitWindow).where(RateLimitWindow.window_start < window - timedelta(minutes=5)))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Rate limiter unavailable")
        raise LimiterUnavailable() from None
    finally:
        db.close()
    for (key, limit), count in zip(checks, counts, strict=True):
        if count > limit:
            raise RateLimited(key.split(":", 1)[0], max(1, 60 - now.second))
    return counts


def hit(db_factory, key: str, limit: int, *, now: datetime | None = None) -> int:  # noqa: ANN001
    """Counts one request against `key`; raises RateLimited above `limit`. Returns the count in this window."""
    return hit_many(db_factory, [(key, limit)], now=now)[0]


def enabled() -> bool:
    return get_settings().rate_limit_backend == "database"


def check(key: str, limit: int) -> None:
    """Applies one limit if rate limiting is enabled (dependency-level checks for users and organizations)."""
    if not enabled():
        return
    from src.platform.database import get_session_factory

    hit(get_session_factory(), key, limit)


def check_many(checks: list[tuple[str, int]]) -> None:
    if not enabled():
        return
    from src.platform.database import get_session_factory

    hit_many(get_session_factory(), checks)
