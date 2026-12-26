from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row

from apps.api.config import Settings
from apps.api.limits import RateLimiter
from apps.api.middleware import RequestGuardMiddleware
from apps.api.routes.admin import router as admin_router
from apps.api.routes.auth import router as auth_router
from apps.api.routes.workspaces import router as workspaces_router
from core.db import run_migrations
from core.llm import Embedder, LLMClient
from core.queue import RedisJobQueue
from core.sandbox.runner import SandboxRunner, clear_sandbox_staging
from core.storage import FileStorage


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        run_migrations(conn)
    clear_sandbox_staging(settings.artifact_root)
    yield
    queue: Any = app.state.queue
    close = getattr(queue, "close", None)
    if callable(close):
        close()
    limiter: Any = getattr(app.state, "rate_limiter", None)
    close_limiter = getattr(limiter, "close", None)
    if callable(close_limiter):
        close_limiter()


def create_app(
    settings: Settings | None = None,
    *,
    llm: LLMClient | None = None,
    embedder: Embedder | None = None,
    sandbox_runner: SandboxRunner | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    application = FastAPI(
        title="Vietnamese Document Assistant API",
        lifespan=lifespan,
    )
    application.add_middleware(RequestGuardMiddleware, settings=resolved_settings)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    application.state.settings = resolved_settings
    application.state.storage = FileStorage(resolved_settings.upload_dir)
    application.state.queue = RedisJobQueue(resolved_settings.redis_url)
    application.state.rate_limiter = RateLimiter(resolved_settings.redis_url)
    application.state.sandbox_runner = sandbox_runner or SandboxRunner(
        upload_dir=resolved_settings.upload_dir,
        artifact_root=resolved_settings.artifact_root,
        image=resolved_settings.sandbox_image,
    )
    if llm is not None:
        application.state.llm = llm
    if embedder is not None:
        application.state.embedder = embedder
    application.include_router(admin_router)
    application.include_router(auth_router)
    application.include_router(workspaces_router)

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
