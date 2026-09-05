from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, StringConstraints
from typing import Annotated

from src.platform.models.enums import JobStatus

JobTypeStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class JobCreate(BaseModel):
    type: JobTypeStr
    input: Dict[str, Any] = {}


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    type: str
    status: JobStatus
    input: Dict[str, Any]
    result: Optional[Dict[str, Any]]
    error: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]


class IntentParseRequest(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
