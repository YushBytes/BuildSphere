from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, StringConstraints
from typing import Annotated

from src.platform.models.enums import ProjectStatus
from .common import NameStr

DescriptionStr = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NameStr
    slug: Optional[NameStr] = None
    description: Optional[DescriptionStr] = None


class ProjectUpdate(BaseModel):
    """All fields optional — only supplied fields are changed."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[NameStr] = None
    description: Optional[DescriptionStr] = None
    status: Optional[ProjectStatus] = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    name: str
    slug: str
    description: Optional[str]
    status: ProjectStatus
    is_archived: bool
    created_at: datetime
    updated_at: datetime
