from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class TaskCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: UUID
    request_id: UUID
    goal: str
    status: TaskStatus
    result: str | None = None
    created_at: datetime
    updated_at: datetime
