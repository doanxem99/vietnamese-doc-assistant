from __future__ import annotations

import asyncio
import contextlib
import os
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from fastapi.testclient import TestClient
from helpers import (
    FakeSandboxRunner,
    FixedEmbedder,
    parse_sse,
    signup_user,
    tool_response,
)

from apps.api.config import Settings
from apps.api.main import create_app
from apps.api.routes.workspaces import (
    CONVERSATION_BUSY,
    QUESTION_FAILURE_MESSAGE,
    _stream_events_with_close,
)
from core.agent.loop import PROVIDER_FAILURE_ANSWER, STATUS_SEARCHING, STATUS_VERIFYING
from core.agent.verifier import REFUSAL_ANSWER
from core.auth import SESSION_COOKIE_NAME
from core.llm import ChatResponse, LLMProviderError
from core.models import ChunkInsert
from core.repository import (
    create_conversation,
    create_file,
    create_workspace,
    list_conversations,
    list_messages,
    replace_chunks,
    set_file_status,
)

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )


def _app(
    tmp_path: Path,
    llm: Any,
    *,
    sandbox: Any = None,
) -> Any:
    return create_app(
        _settings(tmp_path),
        llm=llm,
        embedder=FixedEmbedder(),
        sandbox_runner=sandbox or FakeSandboxRunner(),  # type: ignore[arg-type]
    )


def _seed_workspace(
    db_conn: psycopg.Connection[dict[str, Any]],
    *,
    owner_user_id: UUID,
) -> UUID:
    workspace = create_workspace(db_conn, "Progress", owner_user_id=owner_user_id)
    file_record = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="contract.pdf",
        file_type="pdf",
        size_bytes=100,
        storage_path=f"{workspace.id}/contract.pdf",
    )
    replace_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Thời hạn thanh toán là 30 ngày.",
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    set_file_status(db_conn, workspace_id=workspace.id, file_id=file_record.id, status="ready")
    db_conn.commit()
    return workspace.id


def test_slow_provider_streams_status_before_answer_and_first_conversation_event(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    class SlowLLM:
        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            timeout_seconds: float | None = None,
        ) -> ChatResponse:
            del messages, tools, temperature, session_id, timeout_seconds
            return tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )

    app = _app(tmp_path, SlowLLM())
    with TestClient(app) as client:
        user = signup_user(client, email="progress-first@example.com")
        workspace_id = _seed_workspace(db_conn, owner_user_id=UUID(user["id"]))
        response = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Thời hạn thanh toán là bao nhiêu ngày?"},
        )

    assert response.status_code == 200
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "conversation"
    conversation_id = events[0][1]["conversation_id"]
    assert conversation_id
    assert "status" in names
    assert names.index("status") < names.index("answer_delta")
    assert events[-1][1]["conversation_id"] == conversation_id
    status_messages = [data["message"] for name, data in events if name == "status"]
    assert STATUS_SEARCHING in status_messages
    assert STATUS_VERIFYING in status_messages


def test_provider_failure_saves_short_message_and_retry_reuses_conversation(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    class FlakyLLM:
        def __init__(self) -> None:
            self.calls = 0

        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            timeout_seconds: float | None = None,
        ) -> ChatResponse:
            del messages, tools, temperature, session_id, timeout_seconds
            self.calls += 1
            if self.calls == 1:
                raise LLMProviderError("provider down")
            return tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )

    llm = FlakyLLM()
    app = _app(tmp_path, llm)
    with TestClient(app) as client:
        user = signup_user(client, email="progress-retry@example.com")
        workspace_id = _seed_workspace(db_conn, owner_user_id=UUID(user["id"]))
        first = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Thời hạn thanh toán là bao nhiêu ngày?"},
        )
        assert first.status_code == 200
        first_events = parse_sse(first.text)
        conversation_id = first_events[0][1]["conversation_id"]
        error_event = next(data for name, data in first_events if name == "error")
        assert error_event["message"] == QUESTION_FAILURE_MESSAGE
        assert error_event["conversation_id"] == conversation_id
        assert llm.calls == 1

        saved_messages = list_messages(
            db_conn,
            workspace_id=workspace_id,
            conversation_id=UUID(conversation_id),
        )
        assert [message.role for message in saved_messages] == ["user", "assistant"]
        assert saved_messages[-1].content == QUESTION_FAILURE_MESSAGE
        run_row = db_conn.execute(
            "SELECT final_answer, verifier_result FROM run_logs WHERE workspace_id = %s",
            (workspace_id,),
        ).fetchone()
        assert run_row is not None
        assert run_row["final_answer"] == PROVIDER_FAILURE_ANSWER
        assert run_row["verifier_result"]["errors"] == ["provider_error"]

        retry = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={
                "question": "Thời hạn thanh toán là bao nhiêu ngày?",
                "conversation_id": conversation_id,
            },
        )
        assert retry.status_code == 200
        retry_events = parse_sse(retry.text)
        assert retry_events[0][1]["conversation_id"] == conversation_id
        assert retry_events[-1][0] == "done"
        assert retry_events[-1][1]["conversation_id"] == conversation_id
        assert llm.calls == 2
        conversations = list_conversations(db_conn, workspace_id)
        assert len(conversations) == 1
        messages = list_messages(
            db_conn,
            workspace_id=workspace_id,
            conversation_id=UUID(conversation_id),
        )
        assert [message.role for message in messages] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        assert messages[-1].content == REFUSAL_ANSWER


def test_second_question_in_active_conversation_returns_409(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    started = threading.Event()
    release = threading.Event()

    class BlockingLLM:
        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            timeout_seconds: float | None = None,
        ) -> ChatResponse:
            del messages, tools, temperature, session_id, timeout_seconds
            started.set()
            assert release.wait(5)
            return tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )

    app = _app(tmp_path, BlockingLLM())
    client1 = TestClient(app)
    client2 = TestClient(app)
    try:
        client1.__enter__()
        client2.__enter__()
        user = signup_user(client1, email="progress-busy@example.com")
        token = client1.cookies.get(SESSION_COOKIE_NAME)
        assert token
        workspace_id = _seed_workspace(db_conn, owner_user_id=UUID(user["id"]))
        conversation = create_conversation(
            db_conn,
            workspace_id=workspace_id,
            title="Busy conversation",
        )
        db_conn.commit()
        first_result: dict[str, Any] = {}

        def run_first() -> None:
            response = client1.post(
                f"/workspaces/{workspace_id}/questions",
                json={
                    "question": "Thời hạn thanh toán là bao nhiêu ngày?",
                    "conversation_id": str(conversation.id),
                },
            )
            first_result["status"] = response.status_code
            first_result["body"] = response.text

        thread = threading.Thread(target=run_first)
        thread.start()
        assert started.wait(5)
        second = client2.post(
            f"/workspaces/{workspace_id}/questions",
            json={
                "question": "Câu hỏi thứ hai?",
                "conversation_id": str(conversation.id),
            },
            headers={"cookie": f"{SESSION_COOKIE_NAME}={token}"},
        )
        assert second.status_code == 409
        assert second.json()["detail"] == CONVERSATION_BUSY
        release.set()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert first_result["status"] == 200
        assert parse_sse(first_result["body"])[-1][0] == "done"
    finally:
        release.set()
        with contextlib.suppress(Exception):
            client2.__exit__(None, None, None)
        with contextlib.suppress(Exception):
            client1.__exit__(None, None, None)


def test_stream_wrapper_closes_generator_and_connection_on_disconnect() -> None:
    provider_calls: list[str] = []
    generator_closed: list[str] = []
    connection_closed: list[str] = []

    def events() -> Generator[str, None, None]:
        try:
            provider_calls.append("first")
            yield "data: first\n\n"
            provider_calls.append("second")
            yield "data: second\n\n"
        finally:
            generator_closed.append("generator")

    async def scenario() -> None:
        stream = _stream_events_with_close(
            events(),
            lambda: connection_closed.append("connection"),
        )
        first = await anext(stream)
        assert first == "data: first\n\n"
        await stream.aclose()

    asyncio.run(scenario())

    assert provider_calls == ["first"]
    assert generator_closed == ["generator"]
    assert connection_closed == ["connection"]
