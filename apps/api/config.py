from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    database_url: str = "postgresql://app:app@db:5432/vietnamese_doc_assistant"
    redis_url: str = "redis://redis:6379/0"
    upload_dir: Path = Path("/data/uploads")
    artifact_root: Path = Path("/data/artifacts")
    sandbox_image: str = "vda-sandbox:local"
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    session_cookie_secure: bool = False
    eval_reports_dir: Path = Path(__file__).resolve().parents[2] / "evals" / "reports"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @classmethod
    def from_env(cls) -> Settings:
        raw_origins = os.environ.get("CORS_ORIGINS", "http://localhost:3000")
        cors_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL",
                "postgresql://app:app@db:5432/vietnamese_doc_assistant",
            ),
            redis_url=os.environ.get("REDIS_URL", "redis://redis:6379/0"),
            upload_dir=Path(os.environ.get("UPLOAD_DIR", "/data/uploads")),
            artifact_root=Path(os.environ.get("ARTIFACT_ROOT", "/data/artifacts")),
            sandbox_image=os.environ.get("SANDBOX_IMAGE", "vda-sandbox:local"),
            session_cookie_secure=os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower()
            in {"1", "true", "yes"},
            eval_reports_dir=Path(
                os.environ.get(
                    "EVAL_REPORTS_DIR",
                    str(Path(__file__).resolve().parents[2] / "evals" / "reports"),
                )
            ),
            cors_origins=cors_origins,
        )
