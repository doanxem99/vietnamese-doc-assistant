from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from helpers import (
    FakeSandboxRunner,
    FixedEmbedder,
    ScriptedLLM,
    parse_sse,
    signup_user,
    tool_response,
)

from apps.api.config import Settings
from apps.api.main import create_app
from core.models import ChunkInsert
from core.repository import create_file, replace_chunks, set_file_status

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def _seed_chunk(
    db_conn: psycopg.Connection[dict[str, Any]],
    workspace_id: UUID,
) -> UUID:
    file_record = create_file(
        db_conn,
        workspace_id=workspace_id,
        original_name="sales.pdf",
        file_type="pdf",
        size_bytes=100,
        storage_path=f"{workspace_id}/sales.pdf",
    )
    replace_chunks(
        db_conn,
        workspace_id=workspace_id,
        file_id=file_record.id,
        chunks=[
            ChunkInsert(
                page_number=2,
                section="Điều 2",
                chunk_index=0,
                content="Doanh thu năm 2026 là 3.136.217.000 đồng.",
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    set_file_status(db_conn, workspace_id=workspace_id, file_id=file_record.id, status="ready")
    db_conn.commit()
    row = db_conn.execute(
        "SELECT id FROM chunks WHERE workspace_id = %s",
        (workspace_id,),
    ).fetchone()
    assert row is not None
    chunk_id = row["id"]
    assert isinstance(chunk_id, UUID)
    return chunk_id


def test_conversations_persist_ordered_messages_and_scope_to_workspace(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    llm = ScriptedLLM([])
    sandbox = FakeSandboxRunner()
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(
        settings,
        llm=llm,
        embedder=FixedEmbedder(),
        sandbox_runner=sandbox,  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        user = signup_user(client, email="history-owner@example.com")
        assert user["id"]
        created = client.post("/workspaces", json={"name": "History workspace"})
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        workspace_uuid = UUID(workspace_id)
        chunk_id = _seed_chunk(db_conn, workspace_uuid)

        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                tool_response("run_python", {"code": "print(3136217000)"}),
                tool_response(
                    "final_answer",
                    {
                        "answer": "Doanh thu năm 2026 là 3.136.217.000 đồng.",
                        "citations": [str(chunk_id)],
                        "artifacts": [str(sandbox.run_id)],
                    },
                ),
            ]
        )
        first = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )
        assert first.status_code == 200, first.text
        first_events = parse_sse(first.text)
        first_done = first_events[-1][1]
        conversation_id = first_done.get("conversation_id")
        assert isinstance(conversation_id, str)

        conversations = client.get(f"/workspaces/{workspace_id}/conversations")
        assert conversations.status_code == 200
        listed = conversations.json()
        assert len(listed) == 1
        assert listed[0]["id"] == conversation_id
        assert listed[0]["title"] == "Doanh thu năm 2026 là bao nhiêu?"

        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        messages = detail.json()["messages"]
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert messages[0]["content"] == "Doanh thu năm 2026 là bao nhiêu?"
        assert messages[1]["content"] == "Doanh thu năm 2026 là 3.136.217.000 đồng."
        assert messages[1]["citations"][0]["chunk_id"] == str(chunk_id)
        assert messages[1]["artifacts"][0]["run_id"] == str(sandbox.run_id)
        assert messages[1]["run_id"] == first_done["run_id"]

        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                tool_response(
                    "final_answer",
                    {
                        "answer": "Doanh thu năm 2026 là 3.136.217.000 đồng.",
                        "citations": [str(chunk_id)],
                        "artifacts": [],
                    },
                ),
            ]
        )
        second = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={
                "question": "Xác nhận lại doanh thu năm 2026?",
                "conversation_id": conversation_id,
            },
        )
        assert second.status_code == 200, second.text
        second_done = parse_sse(second.text)[-1][1]
        assert second_done["conversation_id"] == conversation_id

        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        messages = detail.json()["messages"]
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        assert messages[2]["content"] == "Xác nhận lại doanh thu năm 2026?"
        assert [
            item["id"] for item in client.get(f"/workspaces/{workspace_id}/conversations").json()
        ] == [conversation_id]

        empty_workspace = client.post("/workspaces", json={"name": "Empty history"})
        assert empty_workspace.status_code == 201
        empty_id = empty_workspace.json()["id"]
        assert client.get(f"/workspaces/{empty_id}/conversations").json() == []
        assert (
            client.get(f"/workspaces/{empty_id}/conversations/{conversation_id}").status_code == 404
        )

        logout = client.post("/auth/logout")
        assert logout.status_code == 204
        assert client.get(f"/workspaces/{workspace_id}/conversations").status_code == 401
        assert (
            client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}").status_code
            == 401
        )

        signup_user(client, email="history-other@example.com")
        other_workspace = client.post("/workspaces", json={"name": "Other history"})
        assert other_workspace.status_code == 201
        other_id = other_workspace.json()["id"]
        assert client.get(f"/workspaces/{workspace_id}/conversations").status_code == 404
        assert (
            client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}").status_code
            == 404
        )
        assert (
            client.get(f"/workspaces/{other_id}/conversations/{conversation_id}").status_code == 404
        )
        missing_conversation = client.post(
            f"/workspaces/{other_id}/questions",
            json={
                "question": "Hỏi tiếp",
                "conversation_id": str(uuid4()),
            },
        )
        assert missing_conversation.status_code == 404


def test_followup_run_receives_saved_history_but_new_conversation_does_not(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    llm = ScriptedLLM([])
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(
        settings,
        llm=llm,
        embedder=FixedEmbedder(),
        sandbox_runner=FakeSandboxRunner(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        signup_user(client, email="followup@example.com")
        created = client.post("/workspaces", json={"name": "Follow-up workspace"})
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        chunk_id = _seed_chunk(db_conn, UUID(workspace_id))

        first_question = "Doanh thu năm 2026 là bao nhiêu?"
        first_answer = "Doanh thu năm 2026 là 3.136.217.000 đồng."
        answer_response = tool_response(
            "final_answer",
            {
                "answer": first_answer,
                "citations": [str(chunk_id)],
                "artifacts": [],
            },
        )
        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                answer_response,
            ]
        )
        first = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": first_question},
        )
        assert first.status_code == 200, first.text
        conversation_id = parse_sse(first.text)[-1][1]["conversation_id"]

        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                answer_response,
            ]
        )
        second_question = "Xác nhận lại doanh thu năm 2026?"
        second = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": second_question, "conversation_id": conversation_id},
        )
        assert second.status_code == 200, second.text

        followup_messages = llm.message_batches[2]
        assert [message.role for message in followup_messages] == [
            "system",
            "user",
            "assistant",
            "user",
        ]
        assert followup_messages[1].content == first_question
        assert followup_messages[2].content == first_answer
        assert followup_messages[3].content == second_question
        assert "Lịch sử hội thoại chỉ để hiểu câu hỏi" in (followup_messages[0].content or "")

        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                answer_response,
            ]
        )
        fresh_question = "Kiểm tra lại doanh thu 2026?"
        fresh = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": fresh_question},
        )
        assert fresh.status_code == 200, fresh.text
        fresh_conversation_id = parse_sse(fresh.text)[-1][1]["conversation_id"]
        assert fresh_conversation_id != conversation_id
        fresh_messages = llm.message_batches[4]
        assert [message.role for message in fresh_messages] == ["system", "user"]
        assert fresh_messages[1].content == fresh_question
        assert all(first_question != message.content for message in fresh_messages[1:])


def test_conversation_history_returns_saved_feedback(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    llm = ScriptedLLM([])
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(
        settings,
        llm=llm,
        embedder=FixedEmbedder(),
        sandbox_runner=FakeSandboxRunner(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        signup_user(client, email="feedback-history@example.com")
        created = client.post("/workspaces", json={"name": "Feedback history"})
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        chunk_id = _seed_chunk(db_conn, UUID(workspace_id))
        llm.responses.extend(
            [
                tool_response("search_documents", {"query": "doanh thu"}),
                tool_response(
                    "final_answer",
                    {
                        "answer": "Doanh thu năm 2026 là 3.136.217.000 đồng.",
                        "citations": [str(chunk_id)],
                        "artifacts": [],
                    },
                ),
            ]
        )
        asked = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )
        assert asked.status_code == 200, asked.text
        done = parse_sse(asked.text)[-1][1]
        conversation_id = done["conversation_id"]
        run_id = done["run_id"]

        saved = client.post(
            f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
            json={"rating": -1, "note": "Thiếu trang nguồn"},
        )
        assert saved.status_code == 200, saved.text
        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        assistant = detail.json()["messages"][-1]
        assert assistant["run_id"] == run_id
        assert assistant["feedback_rating"] == -1
        assert assistant["feedback_note"] == "Thiếu trang nguồn"

        updated = client.post(
            f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
            json={"rating": 1, "note": ""},
        )
        assert updated.status_code == 200, updated.text
        detail_after = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail_after.status_code == 200
        assistant_after = detail_after.json()["messages"][-1]
        assert assistant_after["feedback_rating"] == 1
        assert assistant_after["feedback_note"] is None


def test_unverified_answer_notice_in_history_and_exports(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    import pymupdf
    from docx import Document

    from core.agent.verifier import UNVERIFIED_ANSWER_NOTICE

    llm = ScriptedLLM([])
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(
        settings,
        llm=llm,
        embedder=FixedEmbedder(),
        sandbox_runner=FakeSandboxRunner(),  # type: ignore[arg-type]
    )
    bad_answer = "Doanh thu năm 2026 là 9.999.999.999 đồng."
    with TestClient(app) as client:
        signup_user(client, email="notice@example.com")
        workspace = client.post("/workspaces", json={"name": "Notice workspace"})
        assert workspace.status_code == 201
        workspace_id = workspace.json()["id"]
        _seed_chunk(db_conn, UUID(workspace_id))
        llm.responses.extend(
            [
                tool_response(
                    "final_answer",
                    {"answer": bad_answer, "citations": [], "artifacts": []},
                ),
                tool_response(
                    "final_answer",
                    {"answer": bad_answer, "citations": [], "artifacts": []},
                ),
            ]
        )
        response = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )
        assert response.status_code == 200, response.text
        done = parse_sse(response.text)[-1][1]
        assert done["verifier_passed"] is False
        conversation_id = done["conversation_id"]

        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        assistant = detail.json()["messages"][-1]
        assert assistant["verifier_passed"] is False
        assert assistant["limit_reached"] is False

        docx_response = client.get(
            f"/workspaces/{workspace_id}/conversations/{conversation_id}/export/docx"
        )
        assert docx_response.status_code == 200
        document = Document(BytesIO(docx_response.content))
        assert UNVERIFIED_ANSWER_NOTICE in "\n".join(p.text for p in document.paragraphs)

        pdf_response = client.get(
            f"/workspaces/{workspace_id}/conversations/{conversation_id}/export/pdf"
        )
        assert pdf_response.status_code == 200
        with pymupdf.open(stream=pdf_response.content, filetype="pdf") as pdf:  # type: ignore[no-untyped-call]
            pdf_text = "".join(page.get_text() for page in pdf)
        assert UNVERIFIED_ANSWER_NOTICE in pdf_text
