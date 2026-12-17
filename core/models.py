from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

FileStatus = Literal["queued", "processing", "ready", "failed"]


class Workspace(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str
    created_at: datetime


class FileRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    workspace_id: UUID
    original_name: str
    file_type: str
    size_bytes: int
    storage_path: str = Field(exclude=True)
    status: FileStatus
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
