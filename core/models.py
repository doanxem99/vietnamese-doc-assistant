from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

FileStatus = Literal["queued", "processing", "ready", "failed"]
FeedbackRating = Literal[-1, 1]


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
    search_text: str = ""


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
    retryable: bool = True
    profile: dict[str, Any] | None = Field(default=None, exclude=True)
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def detected_problems(self) -> list[str]:
        if not isinstance(self.profile, dict):
            return []
        raw_sheets = self.profile.get("sheets")
        if not isinstance(raw_sheets, list):
            return []
        problems: list[str] = []
        for raw_sheet in raw_sheets:
            if not isinstance(raw_sheet, dict):
                continue
            raw_problems = raw_sheet.get("detected_problems", [])
            if not isinstance(raw_problems, list):
                continue
            for raw_problem in raw_problems:
                problem = str(raw_problem)
                if problem not in problems:
                    problems.append(problem)
        return problems

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cleaning_preview(self) -> dict[str, list[str]]:
        if not isinstance(self.profile, dict):
            return {}
        raw_sheets = self.profile.get("sheets")
        if not isinstance(raw_sheets, list):
            return {}
        preview: dict[str, list[str]] = {}
        for raw_sheet in raw_sheets:
            if not isinstance(raw_sheet, dict):
                continue
            sheet_preview = raw_sheet.get("cleaning_preview")
            if not isinstance(sheet_preview, dict):
                continue
            for raw_column, raw_examples in sheet_preview.items():
                if not isinstance(raw_examples, list):
                    continue
                column = str(raw_column)
                examples = preview.setdefault(column, [])
                for raw_example in raw_examples:
                    example = str(raw_example)
                    if example not in examples and len(examples) < 3:
                        examples.append(example)
        return preview

    @computed_field  # type: ignore[prop-decorator]
    @property
    def clean_applied(self) -> bool:
        if not isinstance(self.profile, dict):
            return False
        raw_sheets = self.profile.get("sheets")
        if not isinstance(raw_sheets, list) or not raw_sheets:
            return False
        for raw_sheet in raw_sheets:
            if not isinstance(raw_sheet, dict):
                return False
            clean_path = raw_sheet.get("clean_csv_path")
            if not isinstance(clean_path, str) or not clean_path:
                return False
        return True


class FeedbackRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    workspace_id: UUID
    run_id: UUID
    rating: FeedbackRating
    note: str | None = None
    created_at: datetime


class User(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    email: str
    is_admin: bool
    created_at: datetime


class UserRecord(User):
    password_hash: str = Field(exclude=True)


class Conversation(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    workspace_id: UUID
    title: str
    created_at: datetime


class ConversationMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    conversation_id: UUID
    workspace_id: UUID
    role: Literal["user", "assistant"]
    content: str
    citations: list[dict[str, Any]]
    artifacts: list[dict[str, Any]]
    run_id: UUID | None = None
    created_at: datetime
    total_tokens: int = 0
    cost_usd: float | None = None
    total_seconds: float = 0.0
    routing_decision: dict[str, Any] | None = None
    model: str | None = None
    verifier_passed: bool | None = None
    limit_reached: bool = False
    feedback_rating: FeedbackRating | None = None
    feedback_note: str | None = None


class ConversationDetail(Conversation):
    messages: list[ConversationMessage]
