from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from helpers import signup_user

from apps.api.config import Settings
from apps.api.main import create_app
from core.agent.verifier import REFUSAL_ANSWER
from core.llm import (
    ChatMessage,
    ChatResponse,
    EmbeddingResponse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)
from core.models import ChunkInsert
from core.repository import create_file, create_workspace, replace_chunks, set_file_status
from core.sandbox.runner import RunPythonResult

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


class ScriptedLLM:
    def __init__(self, responses: list[ChatResponse]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
    ) -> ChatResponse:
        del messages, tools, temperature, session_id
        self.calls += 1
        return self.responses.pop(0)


class FixedEmbedder:
    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        return EmbeddingResponse(vectors=[[1.0, 0.0, 0.0] for _ in texts])


class FakeSandboxRunner:
    def __init__(self) -> None:
        self.run_id = uuid4()
        self.calls: list[tuple[UUID, str]] = []

    def run_python(
        self,
        workspace_id: UUID,
        code: str,
        *,
        data_files: dict[str, str] | None = None,
    ) -> RunPythonResult:
        del data_files
        self.calls.append((workspace_id, code))
        return RunPythonResult(
            run_id=self.run_id,
            stdout="3136217000\n",
            stderr="",
            exit_code=0,
            timed_out=False,
        )


def tool_response(name: str, arguments: dict[str, Any]) -> ChatResponse:
    return ChatResponse(
        content="",
        tool_calls=[ToolCall(id=f"call_{uuid4().hex[:8]}", name=name, arguments=arguments)],
        usage=TokenUsage(prompt_tokens=5, completion_tokens=1, total_tokens=6),
        finish_reason="tool_calls",
    )


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        event_name = ""
        data: dict[str, Any] = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
        if event_name:
            events.append((event_name, data))
    return events


def _seed_workspace(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    owner_user_id: UUID,
) -> tuple[UUID, UUID]:
    workspace = create_workspace(conn, "Streaming", owner_user_id=owner_user_id)
    file_record = create_file(
        conn,
        workspace_id=workspace.id,
        original_name="sales.pdf",
        file_type="pdf",
        size_bytes=100,
        storage_path=f"{workspace.id}/sales.pdf",
    )
    replace_chunks(
        conn,
        workspace_id=workspace.id,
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
    set_file_status(conn, workspace_id=workspace.id, file_id=file_record.id, status="ready")
    conn.commit()
    return workspace.id, file_record.id


def test_question_stream_emits_answer_citations_artifacts_and_done(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: object,
    tmp_path: Path,
) -> None:
    del redis_client
    sandbox = FakeSandboxRunner()
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "doanh thu"}),
            tool_response("run_python", {"code": "print(3136217000)"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Doanh thu năm 2026 là 3.136.217.000 đồng.",
                    "citations": [],
                    "artifacts": [str(sandbox.run_id)],
                },
            ),
        ]
    )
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
        user = signup_user(client, email="streaming-owner@example.com")
        workspace_id, _ = _seed_workspace(db_conn, owner_user_id=UUID(user["id"]))
        chunk_row = db_conn.execute(
            "SELECT id FROM chunks WHERE workspace_id = %s", (workspace_id,)
        ).fetchone()
        assert chunk_row is not None
        chunk_id = chunk_row["id"]
        # Give the scripted agent a real search result to cite.
        llm.responses[-1].tool_calls[0].arguments["citations"] = [str(chunk_id)]
        response = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "answer_delta"
    assert names[-3:] == ["citations", "artifacts", "done"]
    deltas = [data["text"] for name, data in events if name == "answer_delta"]
    assert "".join(deltas) == "Doanh thu năm 2026 là 3.136.217.000 đồng."
    citations = next(data for name, data in events if name == "citations")["citations"]
    assert len(citations) == 1
    assert citations[0]["chunk_id"] == str(chunk_id)
    assert citations[0]["file_name"] == "sales.pdf"
    assert citations[0]["page_number"] == 2
    assert "3.136.217.000" in citations[0]["text"]
    artifacts = next(data for name, data in events if name == "artifacts")["artifacts"]
    assert len(artifacts) == 1
    assert artifacts[0]["run_id"] == str(sandbox.run_id)
    assert "print(3136217000)" in artifacts[0]["code"]
    assert "3136217000" in artifacts[0]["stdout"]
    assert artifacts[0]["files"] == []
    done = events[-1][1]
    assert done["verifier_passed"] is True
    assert done["refusal"] is False
    assert done["run_id"]


def test_question_stream_isolates_workspaces_and_rejects_missing_workspace(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: object,
    tmp_path: Path,
) -> None:
    del redis_client
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "doanh thu"}),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )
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
        user = signup_user(client, email="streaming-isolation@example.com")
        owner_user_id = UUID(user["id"])
        workspace_a, _ = _seed_workspace(db_conn, owner_user_id=owner_user_id)
        workspace_b = create_workspace(db_conn, "Empty workspace", owner_user_id=owner_user_id)
        db_conn.commit()
        response = client.post(
            f"/workspaces/{workspace_b.id}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )
        missing = client.post(
            f"/workspaces/{uuid4()}/questions",
            json={"question": "Doanh thu năm 2026 là bao nhiêu?"},
        )

    assert response.status_code == 200
    assert "3.136.217.000" not in response.text
    assert "sales.pdf" not in response.text
    events = parse_sse(response.text)
    citations = next(data for name, data in events if name == "citations")["citations"]
    assert citations == []
    assert events[-1][1]["refusal"] is True
    assert missing.status_code == 404
    assert workspace_a != workspace_b.id


def test_artifact_endpoint_serves_workspace_file_and_rejects_traversal(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: object,
    tmp_path: Path,
) -> None:
    del redis_client
    artifact_root = tmp_path / "artifacts"
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=artifact_root,
    )
    app = create_app(
        settings,
        llm=ScriptedLLM([]),
        embedder=FixedEmbedder(),
        sandbox_runner=FakeSandboxRunner(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        user = signup_user(client, email="streaming-artifact@example.com")
        owner_user_id = UUID(user["id"])
        workspace_id, _ = _seed_workspace(db_conn, owner_user_id=owner_user_id)
        other_workspace = create_workspace(db_conn, "Other", owner_user_id=owner_user_id)
        db_conn.commit()
        run_id = uuid4()
        target_dir = artifact_root / str(workspace_id) / str(run_id)
        target_dir.mkdir(parents=True)
        (target_dir / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
        served = client.get(f"/workspaces/{workspace_id}/artifacts/{run_id}/chart.png")
        other = client.get(f"/workspaces/{other_workspace.id}/artifacts/{run_id}/chart.png")
        traversal = client.get(
            f"/workspaces/{workspace_id}/artifacts/{run_id}/..%2F..%2Fsecret.txt"
        )
        missing = client.get(f"/workspaces/{workspace_id}/artifacts/{run_id}/missing.png")

    assert served.status_code == 200
    assert served.content.startswith(b"\x89PNG")
    assert other.status_code == 404
    assert traversal.status_code == 404
    assert missing.status_code == 404
