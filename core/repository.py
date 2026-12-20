from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import psycopg

from core.models import ChunkInsert, FeedbackRecord, FileRecord, FileStatus, Workspace

FILE_COLUMNS = (
    "id, workspace_id, original_name, file_type, size_bytes, storage_path, "
    "status, error_message, profile, created_at, updated_at"
)


def _as_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(value)


def _file_from_row(row: dict[str, Any] | None) -> FileRecord | None:
    if row is None:
        return None
    return FileRecord.model_validate(row)


def create_workspace(conn: psycopg.Connection[Any], name: str) -> Workspace:
    row = conn.execute(
        "INSERT INTO workspaces (id, name) VALUES (%s, %s) RETURNING id, name, created_at",
        (uuid4(), name),
    ).fetchone()
    if row is None:
        raise RuntimeError("Workspace insert returned no row")
    return Workspace.model_validate(row)


def list_workspaces(conn: psycopg.Connection[Any]) -> list[Workspace]:
    rows = conn.execute(
        "SELECT id, name, created_at FROM workspaces ORDER BY created_at, id"
    ).fetchall()
    return [Workspace.model_validate(row) for row in rows]


def get_workspace(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
) -> Workspace | None:
    row = conn.execute(
        "SELECT id, name, created_at FROM workspaces WHERE id = %s",
        (_as_uuid(workspace_id),),
    ).fetchone()
    return Workspace.model_validate(row) if row is not None else None


def create_file(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    original_name: str,
    file_type: str,
    size_bytes: int,
    storage_path: str,
    file_id: UUID | None = None,
) -> FileRecord:
    row = conn.execute(
        "INSERT INTO files "
        "(id, workspace_id, original_name, file_type, size_bytes, storage_path, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'queued') "
        f"RETURNING {FILE_COLUMNS}",
        (
            file_id or uuid4(),
            _as_uuid(workspace_id),
            original_name,
            file_type,
            size_bytes,
            storage_path,
        ),
    ).fetchone()
    file_record = _file_from_row(row)
    if file_record is None:
        raise RuntimeError("File insert returned no row")
    return file_record


def list_files(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
) -> list[FileRecord]:
    rows = conn.execute(
        f"SELECT {FILE_COLUMNS} FROM files WHERE workspace_id = %s ORDER BY created_at, id",
        (_as_uuid(workspace_id),),
    ).fetchall()
    return [FileRecord.model_validate(row) for row in rows]


def get_file(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
) -> FileRecord | None:
    row = conn.execute(
        f"SELECT {FILE_COLUMNS} FROM files WHERE id = %s AND workspace_id = %s",
        (_as_uuid(file_id), _as_uuid(workspace_id)),
    ).fetchone()
    return _file_from_row(row)


def _vector_literal(embedding: list[float] | None) -> str | None:
    if embedding is None:
        return None
    return "[" + ",".join(f"{value:.12g}" for value in embedding) + "]"


def replace_chunks(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
    chunks: Sequence[ChunkInsert],
) -> None:
    workspace_uuid = _as_uuid(workspace_id)
    file_uuid = _as_uuid(file_id)
    conn.execute(
        "DELETE FROM chunks WHERE workspace_id = %s AND file_id = %s",
        (workspace_uuid, file_uuid),
    )
    for chunk in chunks:
        conn.execute(
            "INSERT INTO chunks "
            "(id, workspace_id, file_id, page_number, section, chunk_index, content, "
            "embedding, needs_ocr) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)",
            (
                uuid4(),
                workspace_uuid,
                file_uuid,
                chunk.page_number,
                chunk.section,
                chunk.chunk_index,
                chunk.content,
                _vector_literal(chunk.embedding),
                chunk.needs_ocr,
            ),
        )


def set_file_profile(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
    profile: dict[str, Any],
) -> None:
    conn.execute(
        "UPDATE files SET profile = %s::jsonb, updated_at = now() "
        "WHERE id = %s AND workspace_id = %s",
        (
            json.dumps(profile, ensure_ascii=False),
            _as_uuid(file_id),
            _as_uuid(workspace_id),
        ),
    )


def set_file_status(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
    status: FileStatus,
    error_message: str | None = None,
) -> FileRecord | None:
    row = conn.execute(
        "UPDATE files SET status = %s, error_message = %s, updated_at = now() "
        "WHERE id = %s AND workspace_id = %s "
        f"RETURNING {FILE_COLUMNS}",
        (
            status,
            error_message,
            _as_uuid(file_id),
            _as_uuid(workspace_id),
        ),
    ).fetchone()
    return _file_from_row(row)


def reset_failed_file_for_retry(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
) -> FileRecord | None:
    row = conn.execute(
        "UPDATE files SET status = 'queued', error_message = NULL, updated_at = now() "
        "WHERE id = %s AND workspace_id = %s AND status = 'failed' "
        f"RETURNING {FILE_COLUMNS}",
        (_as_uuid(file_id), _as_uuid(workspace_id)),
    ).fetchone()
    return _file_from_row(row)


def create_run_log(
    conn: psycopg.Connection[Any],
    *,
    run_id: UUID,
    workspace_id: UUID | str,
    question: str,
    conversation_id: UUID | None = None,
) -> None:
    conn.execute(
        "INSERT INTO run_logs (id, workspace_id, conversation_id, question) "
        "VALUES (%s, %s, %s, %s)",
        (run_id, _as_uuid(workspace_id), conversation_id, question),
    )


def append_agent_trace(
    conn: psycopg.Connection[Any],
    *,
    run_id: UUID,
    workspace_id: UUID | str,
    step_index: int,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    conn.execute(
        "INSERT INTO agent_traces "
        "(id, run_id, workspace_id, step_index, event_type, payload) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
        (
            uuid4(),
            run_id,
            _as_uuid(workspace_id),
            step_index,
            event_type,
            json.dumps(payload, ensure_ascii=False, default=str),
        ),
    )


def get_run_log(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    run_id: UUID | str,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, workspace_id, question, final_answer, created_at "
        "FROM run_logs WHERE id = %s AND workspace_id = %s",
        (_as_uuid(run_id), _as_uuid(workspace_id)),
    ).fetchone()
    return dict(row) if row is not None else None


def upsert_feedback(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    run_id: UUID | str,
    rating: int,
    note: str | None,
) -> FeedbackRecord:
    row = conn.execute(
        "INSERT INTO feedback (id, workspace_id, run_id, rating, note) "
        "VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (run_id) DO UPDATE SET "
        "rating = EXCLUDED.rating, note = EXCLUDED.note, created_at = now() "
        "RETURNING id, workspace_id, run_id, rating, note, created_at",
        (
            uuid4(),
            _as_uuid(workspace_id),
            _as_uuid(run_id),
            rating,
            note,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("Feedback upsert returned no row")
    return FeedbackRecord.model_validate(row)


def finish_run_log(
    conn: psycopg.Connection[Any],
    *,
    run_id: UUID,
    workspace_id: UUID | str,
    final_answer: str,
    verifier_result: dict[str, Any],
    total_tokens: int,
    cost_usd: float | None,
    total_seconds: float,
) -> None:
    conn.execute(
        "UPDATE run_logs SET final_answer = %s, verifier_result = %s::jsonb, "
        "total_tokens = %s, cost_usd = %s, total_seconds = %s "
        "WHERE id = %s AND workspace_id = %s",
        (
            final_answer,
            json.dumps(verifier_result, ensure_ascii=False, default=str),
            total_tokens,
            cost_usd,
            total_seconds,
            run_id,
            _as_uuid(workspace_id),
        ),
    )
