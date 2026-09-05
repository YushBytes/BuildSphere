from typing import Optional

from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from .mixins import UUIDPKMixin
from datetime import datetime, timezone
from sqlalchemy import DateTime


class AuditLog(UUIDPKMixin, Base):
    """
    Append-only record of a platform action. Never write secrets (passwords,
    API keys, OAuth tokens, raw credentials) into `metadata_` — see
    src/platform/services/audit.py, which is the only place that should
    construct these rows.
    """

    __tablename__ = "platform_audit_logs"

    organization_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    project_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def __repr__(self) -> str:
        return f"<AuditLog action={self.action!r} resource={self.resource_type}:{self.resource_id!r}>"
