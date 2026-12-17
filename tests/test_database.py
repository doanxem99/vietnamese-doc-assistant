from __future__ import annotations

import os
import threading
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.db import MIGRATIONS_DIR, run_migrations

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)

EXPECTED_TABLES = {
    "users",
    "sessions",
    "workspaces",
    "files",
    "chunks",
    "conversations",
    "messages",
    "feedback",
    "run_logs",
    "agent_traces",
}


def test_migrations_create_required_tables(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    rows = db_conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall()
    table_names = {row["table_name"] for row in rows}

    assert table_names >= EXPECTED_TABLES


def test_pgvector_extension_is_enabled(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    row = db_conn.execute("SELECT extname FROM pg_extension WHERE extname = 'vector'").fetchone()

    assert row is not None


def test_migrations_are_idempotent(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    run_migrations(db_conn)
    run_migrations(db_conn)

    row = db_conn.execute("SELECT count(*) AS count FROM schema_migrations").fetchone()
    assert row is not None
    assert row["count"] == len(list(MIGRATIONS_DIR.glob("*.sql")))


def test_concurrent_migrations_do_not_race(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    db_conn.execute("DROP TABLE IF EXISTS schema_migrations")
    db_conn.commit()
    errors: list[BaseException] = []

    def migrate() -> None:
        try:
            with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row) as conn:
                run_migrations(conn)
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    threads = [threading.Thread(target=migrate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    row = db_conn.execute("SELECT count(*) AS count FROM schema_migrations").fetchone()
    assert row is not None
    assert row["count"] == len(list(MIGRATIONS_DIR.glob("*.sql")))
