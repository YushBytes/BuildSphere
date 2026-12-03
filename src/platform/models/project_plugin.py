from sqlalchemy import Enum, ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from .enums import ProjectPluginStatus, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class ProjectPlugin(UUIDPKMixin, TimestampMixin, Base):
    """A plugin enabled for a specific project, with its own configuration."""

    __tablename__ = "platform_project_plugins"
    __table_args__ = (
        UniqueConstraint("project_id", "plugin_id", name="uq_project_plugin"),
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plugin_id: Mapped[str] = mapped_column(
        ForeignKey("platform_plugins.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[ProjectPluginStatus] = mapped_column(
        Enum(ProjectPluginStatus, name="project_plugin_status", values_callable=enum_values),
        default=ProjectPluginStatus.ENABLED,
        nullable=False,
    )

    project: Mapped["Project"] = relationship(back_populates="project_plugins")
    plugin: Mapped["Plugin"] = relationship(back_populates="project_plugins")

    def __repr__(self) -> str:
        return f"<ProjectPlugin project={self.project_id!r} plugin={self.plugin_id!r}>"
