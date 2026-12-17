from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    database_url: str = "postgresql://app:app@db:5432/vietnamese_doc_assistant"
    redis_url: str = "redis://redis:6379/0"
    upload_dir: Path = Path("/data/uploads")
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL",
                "postgresql://app:app@db:5432/vietnamese_doc_assistant",
            ),
            redis_url=os.environ.get("REDIS_URL", "redis://redis:6379/0"),
            upload_dir=Path(os.environ.get("UPLOAD_DIR", "/data/uploads")),
        )
