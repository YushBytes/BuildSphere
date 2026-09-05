from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from src.platform.models.enums import MembershipRole
from .common import NameStr
from .user import UserRead


class OrganizationCreate(BaseModel):
    name: NameStr
    # Optional: if omitted, the service derives a slug from `name`.
    slug: Optional[NameStr] = None


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime


class OrganizationMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: MembershipRole
    created_at: datetime
    user: UserRead
