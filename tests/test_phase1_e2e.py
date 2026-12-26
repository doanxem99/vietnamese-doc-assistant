from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import psycopg

from core.agent.loop import Agent, AgentRunResult
from core.agent.tools import WorkspaceToolkit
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
from core.repository import (
    create_file,
    create_workspace,
    replace_chunks,
    set_file_profile,
    set_file_status,
)
from core.sandbox.runner import RunPythonResult


class ScriptedLLM:
    def __init__(self, responses: list[ChatResponse]) -> None:
        self.responses = list(responses)

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ChatResponse:
        del messages, tools, temperature, session_id, timeout_seconds
        return self.responses.pop(0)


class FixedEmbedder:
    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        return EmbeddingResponse(vectors=[[1.0, 0.0, 0.0] for _ in texts])


class FakeSandbox:
    def __init__(self) -> None:
        self.run_id = uuid4()
        self.data_files: dict[str, str] | None = None

    def run_python(
        self,
        workspace_id: UUID,
        code: str,
        *,
        data_files: dict[str, str] | None = None,
    ) -> RunPythonResult:
        del workspace_id, code
        self.data_files = data_files
        return RunPythonResult(
            run_id=self.run_id,
            stdout="3136217000\n",
            stderr="",
            exit_code=0,
            timed_out=False,
        )


def tool_call(name: str, arguments: dict[str, Any]) -> ChatResponse:
    return ChatResponse(
        content="",
        tool_calls=[ToolCall(id=f"call_{uuid4().hex[:8]}", name=name, arguments=arguments)],
        usage=TokenUsage(prompt_tokens=5, completion_tokens=1, total_tokens=6),
    )


def _seed(conn: psycopg.Connection[dict[str, Any]]) -> tuple[UUID, UUID]:
    workspace = create_workspace(conn, "Phase 1 e2e")
    file_record = create_file(
        conn,
        workspace_id=workspace.id,
        original_name="contract.pdf",
        file_type="pdf",
        size_bytes=100,
        storage_path=f"{workspace.id}/contract.pdf",
    )
    replace_chunks(
        conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        chunks=[
            ChunkInsert(
                page_number=3,
                section="Điều 3",
                chunk_index=0,
                content="Thời hạn thanh toán là 30 ngày. Doanh thu năm 2026 là 3.136.217.000 đồng.",
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    set_file_status(conn, workspace_id=workspace.id, file_id=file_record.id, status="ready")
    conn.commit()
    chunk_id = conn.execute(
        "SELECT id FROM chunks WHERE workspace_id = %s", (workspace.id,)
    ).fetchone()
    assert chunk_id is not None
    return workspace.id, chunk_id["id"]


def _run(
    conn: psycopg.Connection[dict[str, Any]],
    workspace_id: UUID,
    responses: list[ChatResponse],
    sandbox: FakeSandbox,
) -> AgentRunResult:
    toolkit = WorkspaceToolkit(
        conn=conn,
        workspace_id=workspace_id,
        embedder=FixedEmbedder(),
        sandbox_runner=sandbox,  # type: ignore[arg-type]
    )
    return Agent(
        llm=ScriptedLLM(responses),
        toolkit=toolkit,
        conn=conn,
        workspace_id=workspace_id,
    ).run("Câu hỏi kiểm thử")


def test_workspace_toolkit_passes_clean_files_to_sandbox(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Clean mapping")
    file_record = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="expenses_2026.csv",
        file_type="csv",
        size_bytes=100,
        storage_path=f"{workspace.id}/expenses.csv",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày", "Số tiền"],
                    "dtypes": {"Ngày": "str", "Số tiền": "int64"},
                    "row_count": 1,
                    "sample_rows": [],
                    "clean_csv_path": f"{workspace.id}/expenses_CSV.csv",
                }
            ]
        },
    )
    set_file_status(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        status="ready",
    )
    db_conn.commit()
    sandbox = FakeSandbox()
    toolkit = WorkspaceToolkit(
        conn=db_conn,
        workspace_id=workspace.id,
        embedder=FixedEmbedder(),
        sandbox_runner=sandbox,  # type: ignore[arg-type]
    )

    output = toolkit.execute("run_python", {"code": "print(1)"})

    assert output.is_error is False
    assert sandbox.data_files == {
        "expenses_2026.csv": f"{workspace.id}/expenses.csv",
        "clean/expenses_2026_CSV.csv": f"{workspace.id}/expenses_CSV.csv",
    }


def test_workspace_toolkit_mounts_raw_and_clean_tables(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Tables mapping")
    file_record = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="expenses_2026.csv",
        file_type="csv",
        size_bytes=100,
        storage_path=f"{workspace.id}/expenses.csv",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày", "Số tiền"],
                    "dtypes": {"Ngày": "object", "Số tiền": "object"},
                    "row_count": 1,
                    "sample_rows": [],
                    "detected_problems": [],
                    "table_csv_path": f"{workspace.id}/tables/expenses_CSV.csv",
                    "clean_csv_path": None,
                }
            ]
        },
    )
    set_file_status(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_record.id,
        status="ready",
    )
    db_conn.commit()
    sandbox = FakeSandbox()
    toolkit = WorkspaceToolkit(
        conn=db_conn,
        workspace_id=workspace.id,
        embedder=FixedEmbedder(),
        sandbox_runner=sandbox,  # type: ignore[arg-type]
    )

    output = toolkit.execute("run_python", {"code": "print(1)"})

    assert output.is_error is False
    assert sandbox.data_files == {
        "expenses_2026.csv": f"{workspace.id}/expenses.csv",
        "tables/expenses_2026_CSV.csv": f"{workspace.id}/tables/expenses_CSV.csv",
    }


def test_e2e_document_lookup_question(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    workspace_id, chunk_id = _seed(db_conn)
    sandbox = FakeSandbox()
    result = _run(
        db_conn,
        workspace_id,
        [
            tool_call("search_documents", {"query": "thời hạn thanh toán"}),
            tool_call(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày.",
                    "citations": [str(chunk_id)],
                    "artifacts": [],
                },
            ),
        ],
        sandbox,
    )
    assert result.verifier_passed is True
    assert result.citations == [chunk_id]


def test_e2e_calculation_question(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    workspace_id, _ = _seed(db_conn)
    sandbox = FakeSandbox()
    result = _run(
        db_conn,
        workspace_id,
        [
            tool_call("run_python", {"code": "print(3136217000)"}),
            tool_call(
                "final_answer",
                {
                    "answer": "Doanh thu là 3.136.217.000 đồng.",
                    "citations": [],
                    "artifacts": [str(sandbox.run_id)],
                },
            ),
        ],
        sandbox,
    )
    assert result.verifier_passed is True
    assert result.artifacts == [sandbox.run_id]


def test_e2e_mixed_question(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    workspace_id, chunk_id = _seed(db_conn)
    sandbox = FakeSandbox()
    result = _run(
        db_conn,
        workspace_id,
        [
            tool_call("search_documents", {"query": "thời hạn thanh toán"}),
            tool_call("run_python", {"code": "print(3136217000)"}),
            tool_call(
                "final_answer",
                {
                    "answer": "Thời hạn là 30 ngày; doanh thu là 3.136.217.000 đồng.",
                    "citations": [str(chunk_id)],
                    "artifacts": [str(sandbox.run_id)],
                },
            ),
        ],
        sandbox,
    )
    assert result.verifier_passed is True
    assert result.citations == [chunk_id]
    assert result.artifacts == [sandbox.run_id]


def test_e2e_unanswerable_question(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    workspace_id, _ = _seed(db_conn)
    result = _run(
        db_conn,
        workspace_id,
        [
            tool_call(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )
        ],
        FakeSandbox(),
    )
    assert result.verifier_passed is True
    assert result.refusal is True
    assert result.answer == REFUSAL_ANSWER
