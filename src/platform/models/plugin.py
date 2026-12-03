from typing import List, Optional

from sqlalchemy import Enum, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from .enums import PluginStatus, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class Plugin(UUIDPKMixin, TimestampMixin, Base):
    """
    A registered BuildSphere plugin definition (the platform's Plugin Registry).

    `manifest` holds the full plugin definition — db tables, UI components,
    API routes, env vars, etc — as JSON. In Phase 1 this is populated from
    the existing PLUGIN_BLUEPRINTS product knowledge (see
    src/platform/registry/loader.py) rather than re-authored by hand.

    `category` is intentionally a free-form string, not an enum: the set of
    plugin categories will grow as the registry grows, and a DB enum would
    need a migration for every new one.
    """

    __tablename__ = "platform_plugins"

    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[str] = mapped_column(String(50), default="1.0.0", nullable=False)
    category: Mapped[str] = mapped_column(String(100), default="general", nullable=False)
    status: Mapped[PluginStatus] = mapped_column(
        Enum(PluginStatus, name="plugin_status", values_callable=enum_values), default=PluginStatus.ACTIVE, nullable=False
    )
    manifest: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    project_plugins: Mapped[List["ProjectPlugin"]] = relationship(
        back_populates="plugin", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Plugin slug={self.slug!r} version={self.version!r}>"
