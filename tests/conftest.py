from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
import redis
from fastapi.testclient import TestClient
from helpers import signup_user
from psycopg.rows import dict_row

from apps.api.config import Settings
from apps.api.main import create_app
from core.db import run_migrations

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")
_TABLES = (
    "agent_traces, run_logs, feedback, messages, conversations, "
    "chunks, files, workspaces, sessions, users"
)


@pytest.fixture(scope="session")
def migrated_database() -> None:
    with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row) as conn:
        run_migrations(conn)


@pytest.fixture
def db_conn(migrated_database: None) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute(f"TRUNCATE {_TABLES} CASCADE")
        conn.commit()
        yield conn
        conn.execute(f"TRUNCATE {_TABLES} CASCADE")
        conn.commit()


@pytest.fixture
def redis_client() -> Iterator[redis.Redis]:
    client = redis.Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()
    client.close()


@pytest.fixture
def upload_dir(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def api_client(
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
) -> Iterator[TestClient]:
    del db_conn, redis_client
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=upload_dir,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        signup_user(client, email="fixture-user@example.com")
        yield client


@pytest.fixture
def api_user(api_client: TestClient) -> dict[str, Any]:
    response = api_client.get("/auth/me")
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data
