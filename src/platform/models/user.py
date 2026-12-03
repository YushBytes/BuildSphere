from typing import List, Optional

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.platform.database.base import Base
from .enums import UserStatus, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class User(UUIDPKMixin, TimestampMixin, Base):
    """
    A BuildSphere platform user.

    Auth identity is deliberately loose in Phase 1: no login flow exists
    yet, so `hashed_password` is nullable and never populated by any Phase 1
    endpoint, and `oauth_provider`/`oauth_subject` are placeholders for a
    future Google OAuth integration. See src/platform/services/auth.py for
    why "current user" today is a development stub, not real authentication.
    """

    __tablename__ = "platform_users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, name="user_status", values_callable=enum_values), default=UserStatus.ACTIVE, nullable=False
    )

    # Never set by any Phase 1 endpoint — reserved for a future password-auth path.
    hashed_password: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Reserved for a future Google OAuth integration.
    oauth_provider: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    oauth_subject: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    memberships: Mapped[List["OrganizationMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id!r} email={self.email!r}>"
