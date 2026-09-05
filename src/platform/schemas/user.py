from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr

from src.platform.models.enums import UserStatus
from .common import NameStr


class UserCreate(BaseModel):
    email: EmailStr
    name: NameStr


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    status: UserStatus
    created_at: datetime
    updated_at: datetime
