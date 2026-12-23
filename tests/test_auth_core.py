from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from core.auth import (
    hash_password,
    hash_session_token,
    new_session_token,
    normalize_email,
    valid_email,
    verify_password,
)
from core.repository import (
    add_message,
    create_conversation,
    create_session,
    create_user,
    create_workspace,
    delete_session,
    get_conversation,
    get_user_by_email,
    get_user_by_session_hash,
    get_workspace_for_user,
    list_conversations,
    list_messages,
    list_workspaces_for_user,
)


def test_password_hashing_uses_scrypt_with_unique_salts() -> None:
    first = hash_password("mat-khau-du-8-ky-tu")
    second = hash_password("mat-khau-du-8-ky-tu")

    assert first.startswith("scrypt$16384$8$1$")
    assert second.startswith("scrypt$16384$8$1$")
    assert first != second
    assert verify_password("mat-khau-du-8-ky-tu", first) is True
    assert verify_password("mat-khau-sai", first) is False
    assert verify_password("mat-khau-du-8-ky-tu", "not-a-valid-hash") is False


def test_email_normalization_and_validation() -> None:
    assert normalize_email("  User@Example.COM ") == "user@example.com"
    assert valid_email("user@example.com") is True
    assert valid_email("user@localhost") is False
    assert valid_email("not-an-email") is False
    assert valid_email("") is False


def test_session_tokens_are_random_and_stored_hashed() -> None:
    first = new_session_token()
    second = new_session_token()

    assert first != second
    assert len(first) >= 32
    assert hash_session_token(first) == hash_session_token(first)
    assert hash_session_token(first) != first


def test_repository_creates_user_and_rejects_case_insensitive_duplicates(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    user = create_user(
        db_conn,
        email="  Owner@Example.COM ",
        password_hash=hash_password("password-123"),
    )
    db_conn.commit()

    assert user.email == "owner@example.com"
    assert user.is_admin is False
    loaded = get_user_by_email(db_conn, "OWNER@example.com")
    assert loaded is not None
    assert loaded.id == user.id

    with pytest.raises(psycopg.errors.UniqueViolation):
        create_user(
            db_conn,
            email="owner@example.com",
            password_hash=hash_password("another-password"),
        )
    db_conn.rollback()


def test_repository_sessions_respect_expiry_and_delete(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    user = create_user(
        db_conn,
        email="session@example.com",
        password_hash=hash_password("password-123"),
    )
    token_hash = hash_session_token(new_session_token())
    create_session(
        db_conn,
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db_conn.commit()

    loaded = get_user_by_session_hash(db_conn, token_hash)
    assert loaded is not None
    assert loaded.id == user.id

    expired_hash = hash_session_token(new_session_token())
    create_session(
        db_conn,
        user_id=user.id,
        token_hash=expired_hash,
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    db_conn.commit()
    assert get_user_by_session_hash(db_conn, expired_hash) is None

    delete_session(db_conn, token_hash)
    db_conn.commit()
    assert get_user_by_session_hash(db_conn, token_hash) is None


def test_repository_scopes_workspaces_to_owner(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    owner = create_user(
        db_conn,
        email="owner-workspace@example.com",
        password_hash=hash_password("password-123"),
    )
    other = create_user(
        db_conn,
        email="other-workspace@example.com",
        password_hash=hash_password("password-123"),
    )
    owned = create_workspace(db_conn, "Cửa hàng A", owner_user_id=owner.id)
    create_workspace(db_conn, "Cửa hàng B", owner_user_id=other.id)
    legacy = create_workspace(db_conn, "Legacy")
    db_conn.commit()

    listed = list_workspaces_for_user(db_conn, owner.id)
    assert [workspace.id for workspace in listed] == [owned.id]
    assert get_workspace_for_user(db_conn, owned.id, owner.id) is not None
    assert get_workspace_for_user(db_conn, owned.id, other.id) is None
    assert get_workspace_for_user(db_conn, legacy.id, owner.id) is None


def test_repository_round_trips_conversations_and_ordered_messages(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    owner = create_user(
        db_conn,
        email="history@example.com",
        password_hash=hash_password("password-123"),
    )
    workspace = create_workspace(db_conn, "History", owner_user_id=owner.id)
    other_workspace = create_workspace(db_conn, "Other", owner_user_id=owner.id)
    first = create_conversation(db_conn, workspace_id=workspace.id, title="Câu hỏi đầu")
    second = create_conversation(db_conn, workspace_id=workspace.id, title="Câu hỏi sau")
    run_id = uuid4()
    db_conn.execute(
        "INSERT INTO run_logs (id, workspace_id, conversation_id, question) "
        "VALUES (%s, %s, %s, %s)",
        (run_id, workspace.id, first.id, "Câu hỏi đầu"),
    )
    db_conn.commit()

    user_message = add_message(
        db_conn,
        conversation_id=first.id,
        workspace_id=workspace.id,
        role="user",
        content="Câu hỏi đầu",
        citations=[],
        artifacts=[],
    )
    assistant_message = add_message(
        db_conn,
        conversation_id=first.id,
        workspace_id=workspace.id,
        role="assistant",
        content="Câu trả lời",
        citations=[{"chunk_id": str(uuid4()), "file_name": "contract.pdf"}],
        artifacts=[{"run_id": str(run_id), "code": "print(1)", "files": []}],
        run_id=run_id,
    )
    db_conn.commit()

    conversations = list_conversations(db_conn, workspace.id)
    assert [item.id for item in conversations] == [second.id, first.id]
    detail = get_conversation(db_conn, workspace_id=workspace.id, conversation_id=first.id)
    assert detail is not None
    assert detail.title == "Câu hỏi đầu"
    assert (
        get_conversation(
            db_conn,
            workspace_id=other_workspace.id,
            conversation_id=first.id,
        )
        is None
    )

    messages = list_messages(db_conn, workspace_id=workspace.id, conversation_id=first.id)
    assert [message.id for message in messages] == [user_message.id, assistant_message.id]
    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[1].citations[0]["file_name"] == "contract.pdf"
    assert messages[1].artifacts[0]["run_id"] == str(run_id)
    assert messages[1].run_id == run_id
