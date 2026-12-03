from datetime import datetime
from typing import Annotated, Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..models.enums import BoomRunStatus, StageStatus

DescriptionStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
IdempotencyKeyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
FigmaTagStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class RunCreate(BaseModel):
    description: DescriptionStr
    figma_tags: Optional[List[FigmaTagStr]] = Field(default=None, max_length=50)
    idempotency_key: Optional[IdempotencyKeyStr] = None


class StageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    sequence: int
    status: StageStatus
    attempt_count: int
    max_attempts: int
    output: Optional[Dict[str, Any]]
    error: Optional[str]
    next_retry_at: Optional[datetime]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    job_id: str
    status: BoomRunStatus
    idempotency_key: Optional[str]
    input: Dict[str, Any]
    plan: Optional[Dict[str, Any]]
    result: Optional[Dict[str, Any]]
    error: Optional[str]
    cancellation_requested_at: Optional[datetime]
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    stages: List[StageRead] = []


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    seq: int
    stage_id: Optional[str]
    event_type: str
    payload: Dict[str, Any]
    created_at: datetime
