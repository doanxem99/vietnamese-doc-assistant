from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

FileStatus = Literal["queued", "processing", "ready", "failed"]


class Workspace(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str
    created_at: datetime


class ChunkInsert(BaseModel):
    model_config = ConfigDict(frozen=True)

    page_number: int | None = None
    section: str | None = None
    chunk_index: int
    content: str
    embedding: list[float] | None = None
    needs_ocr: bool = False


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
    profile: dict[str, Any] | None = Field(default=None, exclude=True)
    created_at: datetime
    updated_at: datetime
