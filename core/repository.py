from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg

from core.auth import normalize_email
from core.ingestion.normalization import build_search_text, normalize_text_nfc
from core.models import (
    ChunkInsert,
    Conversation,
    ConversationMessage,
    FeedbackRecord,
    FileRecord,
    FileStatus,
    UserRecord,
    Workspace,
)

FILE_COLUMNS = (
    "id, workspace_id, original_name, file_type, size_bytes, storage_path, "
    "status, error_message, retryable, profile, created_at, updated_at"
)


def _as_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(value)


def _file_from_row(row: dict[str, Any] | None) -> FileRecord | None:
    if row is None:
        return None
    return FileRecord.model_validate(row)


def create_workspace(
    conn: psycopg.Connection[Any],
    name: str,
    *,
    owner_user_id: UUID | None = None,
) -> Workspace:
    row = conn.execute(
        "INSERT INTO workspaces (id, name, owner_user_id) VALUES (%s, %s, %s) "
        "RETURNING id, name, created_at",
        (uuid4(), name, owner_user_id),
    ).fetchone()
    if row is None:
        raise RuntimeError("Workspace insert returned no row")
    return Workspace.model_validate(row)


def list_workspaces(conn: psycopg.Connection[Any]) -> list[Workspace]:
    rows = conn.execute(
        "SELECT id, name, created_at FROM workspaces ORDER BY created_at, id"
    ).fetchall()
    return [Workspace.model_validate(row) for row in rows]


def list_workspaces_for_user(
    conn: psycopg.Connection[Any],
    user_id: UUID,
) -> list[Workspace]:
    rows = conn.execute(
        "SELECT id, name, created_at FROM workspaces "
        "WHERE owner_user_id = %s ORDER BY created_at, id",
        (user_id,),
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


def get_workspace_for_user(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
    user_id: UUID,
) -> Workspace | None:
    row = conn.execute(
        "SELECT id, name, created_at FROM workspaces WHERE id = %s AND owner_user_id = %s",
        (_as_uuid(workspace_id), user_id),
    ).fetchone()
    return Workspace.model_validate(row) if row is not None else None


_USER_COLUMNS = "id, email, password_hash, is_admin, created_at"
_CONVERSATION_COLUMNS = "id, workspace_id, title, created_at"
_MESSAGE_COLUMNS = (
    "id, conversation_id, workspace_id, role, content, citations, artifacts, run_id, created_at"
)
_MESSAGE_SELECT_COLUMNS = (
    "m.id, m.conversation_id, m.workspace_id, m.role, m.content, m.citations, "
    "m.artifacts, m.run_id, m.created_at, "
    "COALESCE(r.total_tokens, 0) AS total_tokens, r.cost_usd, "
    "COALESCE(r.total_seconds, 0.0) AS total_seconds, "
    "r.routing_decision, r.model, "
    "(r.verifier_result->>'passed')::boolean AS verifier_passed, "
    "COALESCE((r.verifier_result->>'limit_reached')::boolean, false) AS limit_reached, "
    "f.rating AS feedback_rating, f.note AS feedback_note"
)


def create_user(
    conn: psycopg.Connection[Any],
    *,
    email: str,
    password_hash: str,
    is_admin: bool = False,
) -> UserRecord:
    row = conn.execute(
        "INSERT INTO users (id, email, password_hash, is_admin) "
        f"VALUES (%s, %s, %s, %s) RETURNING {_USER_COLUMNS}",
        (uuid4(), normalize_email(email), password_hash, is_admin),
    ).fetchone()
    if row is None:
        raise RuntimeError("User insert returned no row")
    return UserRecord.model_validate(row)


def update_user_password(
    conn: psycopg.Connection[Any],
    *,
    user_id: UUID,
    password_hash: str,
) -> UserRecord | None:
    row = conn.execute(
        f"UPDATE users SET password_hash = %s WHERE id = %s RETURNING {_USER_COLUMNS}",
        (password_hash, user_id),
    ).fetchone()
    return UserRecord.model_validate(row) if row is not None else None


def delete_sessions_for_user(
    conn: psycopg.Connection[Any],
    *,
    user_id: UUID,
) -> int:
    rows = conn.execute(
        "DELETE FROM sessions WHERE user_id = %s RETURNING id",
        (user_id,),
    ).fetchall()
    return len(rows)


def get_user_by_email(
    conn: psycopg.Connection[Any],
    email: str,
) -> UserRecord | None:
    row = conn.execute(
        f"SELECT {_USER_COLUMNS} FROM users WHERE lower(email) = %s",
        (normalize_email(email),),
    ).fetchone()
    return UserRecord.model_validate(row) if row is not None else None


def get_user_by_id(
    conn: psycopg.Connection[Any],
    user_id: UUID,
) -> UserRecord | None:
    row = conn.execute(
        f"SELECT {_USER_COLUMNS} FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    return UserRecord.model_validate(row) if row is not None else None


def create_session(
    conn: psycopg.Connection[Any],
    *,
    user_id: UUID,
    token_hash: str,
    expires_at: datetime,
) -> None:
    conn.execute(
        "INSERT INTO sessions (id, user_id, token_hash, expires_at) VALUES (%s, %s, %s, %s)",
        (uuid4(), user_id, token_hash, expires_at),
    )


def get_user_by_session_hash(
    conn: psycopg.Connection[Any],
    token_hash: str,
) -> UserRecord | None:
    row = conn.execute(
        "SELECT u.id, u.email, u.password_hash, u.is_admin, u.created_at "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = %s AND s.expires_at > now()",
        (token_hash,),
    ).fetchone()
    return UserRecord.model_validate(row) if row is not None else None


def delete_session(
    conn: psycopg.Connection[Any],
    token_hash: str,
) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


def create_conversation(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID,
    title: str,
) -> Conversation:
    row = conn.execute(
        "INSERT INTO conversations (id, workspace_id, title, created_at) "
        "VALUES (%s, %s, %s, clock_timestamp()) "
        f"RETURNING {_CONVERSATION_COLUMNS}",
        (uuid4(), workspace_id, title),
    ).fetchone()
    if row is None:
        raise RuntimeError("Conversation insert returned no row")
    return Conversation.model_validate(row)


def list_conversations(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
) -> list[Conversation]:
    rows = conn.execute(
        f"SELECT {_CONVERSATION_COLUMNS} FROM conversations "
        "WHERE workspace_id = %s ORDER BY created_at DESC, id DESC",
        (_as_uuid(workspace_id),),
    ).fetchall()
    return [Conversation.model_validate(row) for row in rows]


def get_conversation(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    conversation_id: UUID | str,
) -> Conversation | None:
    row = conn.execute(
        f"SELECT {_CONVERSATION_COLUMNS} FROM conversations WHERE id = %s AND workspace_id = %s",
        (_as_uuid(conversation_id), _as_uuid(workspace_id)),
    ).fetchone()
    return Conversation.model_validate(row) if row is not None else None


def add_message(
    conn: psycopg.Connection[Any],
    *,
    conversation_id: UUID,
    workspace_id: UUID,
    role: str,
    content: str,
    citations: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    run_id: UUID | None = None,
) -> ConversationMessage:
    row = conn.execute(
        "INSERT INTO messages "
        "(id, conversation_id, workspace_id, role, content, citations, artifacts, "
        "run_id, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, clock_timestamp()) "
        f"RETURNING {_MESSAGE_COLUMNS}",
        (
            uuid4(),
            conversation_id,
            workspace_id,
            role,
            content,
            json.dumps(citations, ensure_ascii=False, default=str),
            json.dumps(artifacts, ensure_ascii=False, default=str),
            run_id,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("Message insert returned no row")
    return ConversationMessage.model_validate(row)


def find_file_by_name(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    original_name: str,
) -> FileRecord | None:
    row = conn.execute(
        f"SELECT {FILE_COLUMNS} FROM files "
        "WHERE workspace_id = %s AND original_name = %s "
        "ORDER BY created_at DESC, id DESC LIMIT 1",
        (_as_uuid(workspace_id), original_name),
    ).fetchone()
    return _file_from_row(row)


def delete_file_record(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
) -> bool:
    row = conn.execute(
        "DELETE FROM files WHERE id = %s AND workspace_id = %s RETURNING id",
        (_as_uuid(file_id), _as_uuid(workspace_id)),
    ).fetchone()
    return row is not None


def delete_conversation_record(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    conversation_id: UUID | str,
) -> list[UUID] | None:
    workspace_uuid = _as_uuid(workspace_id)
    conversation_uuid = _as_uuid(conversation_id)
    rows = conn.execute(
        "SELECT id FROM run_logs WHERE workspace_id = %s AND conversation_id = %s",
        (workspace_uuid, conversation_uuid),
    ).fetchall()
    run_ids = [row["id"] for row in rows]
    conn.execute(
        "DELETE FROM run_logs WHERE workspace_id = %s AND conversation_id = %s",
        (workspace_uuid, conversation_uuid),
    )
    row = conn.execute(
        "DELETE FROM conversations WHERE id = %s AND workspace_id = %s RETURNING id",
        (conversation_uuid, workspace_uuid),
    ).fetchone()
    return run_ids if row is not None else None


def delete_workspace_for_user(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    user_id: UUID,
) -> bool:
    row = conn.execute(
        "DELETE FROM workspaces WHERE id = %s AND owner_user_id = %s RETURNING id",
        (_as_uuid(workspace_id), user_id),
    ).fetchone()
    return row is not None


def list_messages(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    conversation_id: UUID | str,
) -> list[ConversationMessage]:
    rows = conn.execute(
        f"SELECT {_MESSAGE_SELECT_COLUMNS} FROM messages m "
        "LEFT JOIN run_logs r ON r.id = m.run_id "
        "LEFT JOIN feedback f ON f.run_id = m.run_id "
        "WHERE m.workspace_id = %s AND m.conversation_id = %s "
        "ORDER BY m.created_at, m.id",
        (_as_uuid(workspace_id), _as_uuid(conversation_id)),
    ).fetchall()
    return [ConversationMessage.model_validate(row) for row in rows]


def list_recent_messages(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    conversation_id: UUID | str,
    limit: int = 6,
) -> list[ConversationMessage]:
    rows = conn.execute(
        f"SELECT {_MESSAGE_COLUMNS} FROM messages "
        "WHERE workspace_id = %s AND conversation_id = %s "
        "ORDER BY created_at DESC, id DESC LIMIT %s",
        (_as_uuid(workspace_id), _as_uuid(conversation_id), limit),
    ).fetchall()
    return [ConversationMessage.model_validate(row) for row in reversed(rows)]


def delete_user_account(
    conn: psycopg.Connection[Any],
    *,
    user_id: UUID,
) -> list[UUID]:
    rows = conn.execute(
        "SELECT id FROM workspaces WHERE owner_user_id = %s FOR UPDATE",
        (user_id,),
    ).fetchall()
    workspace_ids = [row["id"] for row in rows]
    conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
    return workspace_ids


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
    file_row = conn.execute(
        "SELECT original_name FROM files WHERE id = %s AND workspace_id = %s",
        (file_uuid, workspace_uuid),
    ).fetchone()
    file_name = str(file_row["original_name"]) if file_row is not None else ""
    conn.execute(
        "DELETE FROM chunks WHERE workspace_id = %s AND file_id = %s",
        (workspace_uuid, file_uuid),
    )
    for chunk in chunks:
        content = normalize_text_nfc(chunk.content)
        search_text = chunk.search_text or build_search_text(
            file_name,
            chunk.section,
            content,
        )
        conn.execute(
            "INSERT INTO chunks "
            "(id, workspace_id, file_id, page_number, section, chunk_index, content, "
            "search_text, search_vector, embedding, needs_ocr) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, to_tsvector('simple', %s), "
            "%s::vector, %s)",
            (
                uuid4(),
                workspace_uuid,
                file_uuid,
                chunk.page_number,
                chunk.section,
                chunk.chunk_index,
                content,
                search_text,
                search_text,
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
    retryable: bool | None = None,
) -> FileRecord | None:
    row = conn.execute(
        "UPDATE files SET status = %s, error_message = %s, "
        "retryable = COALESCE(%s, retryable), updated_at = now() "
        "WHERE id = %s AND workspace_id = %s "
        f"RETURNING {FILE_COLUMNS}",
        (
            status,
            error_message,
            retryable,
            _as_uuid(file_id),
            _as_uuid(workspace_id),
        ),
    ).fetchone()
    return _file_from_row(row)


def increment_ingestion_attempts(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
) -> int:
    row = conn.execute(
        "UPDATE files SET ingestion_attempts = ingestion_attempts + 1 "
        "WHERE id = %s AND workspace_id = %s RETURNING ingestion_attempts",
        (_as_uuid(file_id), _as_uuid(workspace_id)),
    ).fetchone()
    return int(row["ingestion_attempts"]) if row is not None else 0


def list_unfinished_ingestion_files(
    conn: psycopg.Connection[Any],
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, workspace_id, ingestion_attempts FROM files "
        "WHERE status IN ('queued', 'processing') ORDER BY created_at, id"
    ).fetchall()
    return [dict(row) for row in rows]


def reset_failed_file_for_retry(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    file_id: UUID | str,
) -> FileRecord | None:
    row = conn.execute(
        "UPDATE files SET status = 'queued', error_message = NULL, "
        "retryable = true, ingestion_attempts = 0, updated_at = now() "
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
    model: str | None = None,
    routing_decision: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO run_logs "
        "(id, workspace_id, conversation_id, question, model, routing_decision) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
        (
            run_id,
            _as_uuid(workspace_id),
            conversation_id,
            question,
            model,
            json.dumps(routing_decision, ensure_ascii=False)
            if routing_decision is not None
            else None,
        ),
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
