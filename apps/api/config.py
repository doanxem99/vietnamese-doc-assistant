from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from apps.api.limits import (
    AUTH_RATE_WINDOW_SECONDS,
    DEFAULT_LOGIN_RATE_LIMIT,
    DEFAULT_QUESTION_DAILY_LIMIT,
    DEFAULT_REQUEST_MAX_BYTES,
    DEFAULT_SIGNUP_RATE_LIMIT,
    SIGNUP_RATE_WINDOW_SECONDS,
)

DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
DEFAULT_TRUSTED_PROXY_IPS = "127.0.0.1,::1,testclient"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _trusted_proxy_ips(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    database_url: str = "postgresql://app:app@db:5432/vietnamese_doc_assistant"
    redis_url: str = "redis://redis:6379/0"
    upload_dir: Path = Path("/data/uploads")
    artifact_root: Path = Path("/data/artifacts")
    sandbox_image: str = "vda-sandbox:local"
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    max_request_bytes: int = DEFAULT_REQUEST_MAX_BYTES
    session_cookie_secure: bool = False
    signup_enabled: bool = True
    login_rate_limit: int = DEFAULT_LOGIN_RATE_LIMIT
    login_rate_window_seconds: int = AUTH_RATE_WINDOW_SECONDS
    signup_rate_limit: int = DEFAULT_SIGNUP_RATE_LIMIT
    signup_rate_window_seconds: int = SIGNUP_RATE_WINDOW_SECONDS
    question_daily_limit: int = DEFAULT_QUESTION_DAILY_LIMIT
    trusted_proxy_ips: list[str] = Field(
        default_factory=lambda: _trusted_proxy_ips(DEFAULT_TRUSTED_PROXY_IPS)
    )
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
            max_request_bytes=_env_int("MAX_REQUEST_BYTES", DEFAULT_REQUEST_MAX_BYTES),
            session_cookie_secure=_env_bool("SESSION_COOKIE_SECURE", False),
            signup_enabled=_env_bool("SIGNUP_ENABLED", True),
            login_rate_limit=_env_int("LOGIN_RATE_LIMIT", DEFAULT_LOGIN_RATE_LIMIT),
            login_rate_window_seconds=_env_int(
                "LOGIN_RATE_WINDOW_SECONDS", AUTH_RATE_WINDOW_SECONDS
            ),
            signup_rate_limit=_env_int("SIGNUP_RATE_LIMIT", DEFAULT_SIGNUP_RATE_LIMIT),
            signup_rate_window_seconds=_env_int(
                "SIGNUP_RATE_WINDOW_SECONDS", SIGNUP_RATE_WINDOW_SECONDS
            ),
            question_daily_limit=_env_int("QUESTION_DAILY_LIMIT", DEFAULT_QUESTION_DAILY_LIMIT),
            trusted_proxy_ips=_trusted_proxy_ips(
                os.environ.get("TRUSTED_PROXY_IPS", DEFAULT_TRUSTED_PROXY_IPS)
            ),
            eval_reports_dir=Path(
                os.environ.get(
                    "EVAL_REPORTS_DIR",
                    str(Path(__file__).resolve().parents[2] / "evals" / "reports"),
                )
            ),
            cors_origins=cors_origins,
        )
