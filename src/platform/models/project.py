from datetime import datetime
from typing import List, Optional

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from .enums import ProjectStatus, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class Project(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "platform_projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_project_org_slug"),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus, name="project_status", values_callable=enum_values), default=ProjectStatus.DRAFT, nullable=False
    )
    # Soft-archive marker, independent of lifecycle `status` — an archived
    # project keeps whatever status it had when archived.
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="projects")
    project_plugins: Mapped[List["ProjectPlugin"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    jobs: Mapped[List["Job"]] = relationship(back_populates="project", cascade="all, delete-orphan")

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    def __repr__(self) -> str:
        return f"<Project id={self.id!r} slug={self.slug!r} status={self.status!r}>"
