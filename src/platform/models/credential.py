from typing import Optional

from sqlalchemy import Enum, ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.database.base import Base
from .enums import CredentialType, enum_values
from .mixins import TimestampMixin, UUIDPKMixin


class Credential(UUIDPKMixin, TimestampMixin, Base):
    """
    Storage-boundary foundation for external service credentials
    (Stripe, Google OAuth, SendGrid, ...) that later provisioning phases
    will create.

    CRITICAL: this table NEVER holds a plaintext secret. `secret_ref` is a
    pointer/handle into a real secrets manager (e.g. a Vault path, an AWS
    Secrets Manager ARN, or a KMS-encrypted blob id) that does not exist
    yet — Phase 1 only builds the abstraction and storage boundary. No
    Phase 1 code path writes an actual API key/token into `secret_ref` or
    `metadata_`; that wiring is explicitly deferred to the provisioning
    phase that owns a real secrets manager.
    """

    __tablename__ = "platform_credentials"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "project_id", "provider", "credential_type",
            name="uq_credential_scope_provider_type",
        ),
    )

    organization_id: Mapped[str] = mapped_column(
        ForeignKey("platform_organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Nullable: a credential can be org-wide, or scoped to one project.
    project_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("platform_projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    credential_type: Mapped[CredentialType] = mapped_column(
        Enum(CredentialType, name="credential_type", values_callable=enum_values), nullable=False
    )
    # Pointer into a future secrets manager. Never a raw secret value.
    secret_ref: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)

    def __repr__(self) -> str:
        return f"<Credential org={self.organization_id!r} provider={self.provider!r}>"
