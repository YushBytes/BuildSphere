"""Minimal erasure receipt retained independently of the project row."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base

from .mixins import UUIDPKMixin


class ProjectErasure(UUIDPKMixin, Base):
    __tablename__ = "platform_project_erasures"

    target_project_id: Mapped[str] = mapped_column(String(36), unique=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("platform_organizations.id", ondelete="CASCADE"))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("platform_users.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(32))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
