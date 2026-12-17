from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
from fastapi import Request
from psycopg.rows import dict_row

from apps.api.config import Settings
from core.llm import Embedder, LLMClient, OpenCodeGoClient, OpenCodeGoConfig
from core.queue import JobQueue
from core.sandbox.runner import SandboxRunner
from core.storage import FileStorage


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_llm(request: Request) -> LLMClient:
    llm: LLMClient | None = getattr(request.app.state, "llm", None)
    if llm is not None:
        return llm
    provider = getattr(request.app.state, "provider", None)
    if provider is None:
        provider = OpenCodeGoClient(OpenCodeGoConfig.from_env())
        request.app.state.provider = provider
    return provider


def get_embedder(request: Request) -> Embedder:
    embedder: Embedder | None = getattr(request.app.state, "embedder", None)
    if embedder is not None:
        return embedder
    provider = getattr(request.app.state, "provider", None)
    if provider is None:
        provider = OpenCodeGoClient(OpenCodeGoConfig.from_env())
        request.app.state.provider = provider
    return provider


def get_sandbox_runner(request: Request) -> SandboxRunner:
    runner: SandboxRunner = request.app.state.sandbox_runner
    return runner


def get_db(request: Request) -> Iterator[psycopg.Connection[Any]]:
    settings = get_settings(request)
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


def get_storage(request: Request) -> FileStorage:
    storage: FileStorage = request.app.state.storage
    return storage


def get_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.queue
    return queue
