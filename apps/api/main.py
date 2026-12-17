from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI
from psycopg.rows import dict_row

from apps.api.config import Settings
from apps.api.routes.workspaces import router as workspaces_router
from core.db import run_migrations
from core.queue import RedisJobQueue
from core.storage import FileStorage


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        run_migrations(conn)
    yield
    queue: Any = app.state.queue
    close = getattr(queue, "close", None)
    if callable(close):
        close()


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    application = FastAPI(
        title="Vietnamese Document Assistant API",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.storage = FileStorage(resolved_settings.upload_dir)
    application.state.queue = RedisJobQueue(resolved_settings.redis_url)
    application.include_router(workspaces_router)

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
