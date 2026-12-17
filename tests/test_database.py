from __future__ import annotations

from typing import Any

import psycopg

from core.db import MIGRATIONS_DIR, run_migrations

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
