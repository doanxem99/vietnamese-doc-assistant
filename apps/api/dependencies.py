from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
from fastapi import Request
from psycopg.rows import dict_row

from apps.api.config import Settings
from core.queue import JobQueue
from core.storage import FileStorage


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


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
