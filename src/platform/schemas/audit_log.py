from datetime import datetime
from typing import Any, Dict, Optional, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from src.platform.models import AuditLog


class AuditLogRead(BaseModel):
    # NOT from_attributes: every SQLAlchemy model carries a class-level
    # `.metadata` attribute (its schema registry) that would shadow our
    # `metadata` field during automatic ORM attribute lookup. Build these
    # explicitly via `from_model()` instead — see its docstring.
    model_config = ConfigDict(populate_by_name=True)

    id: str
    organization_id: Optional[str]
    user_id: Optional[str]
    project_id: Optional[str]
    action: str
    resource_type: str
    resource_id: str
    metadata_: Dict[str, Any] = Field(alias="metadata")
    created_at: datetime

    @classmethod
    def from_model(cls, entry: "AuditLog") -> "AuditLogRead":
        return cls(
            id=entry.id, organization_id=entry.organization_id, user_id=entry.user_id,
            project_id=entry.project_id, action=entry.action, resource_type=entry.resource_type,
            resource_id=entry.resource_id, metadata=entry.metadata_, created_at=entry.created_at,
        )
