from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import uuid4

import psycopg
import pytest

from core.agent.loop import (
    LIMIT_ANSWER,
    PROVIDER_FAILURE_ANSWER,
    SEARCH_LIMIT_NOTE,
    STATUS_SEARCHING,
    STATUS_SYNTHESIZING,
    STATUS_VERIFYING,
    Agent,
    AgentRunResult,
    build_history_messages,
)
from core.agent.prompts import build_workspace_summary
from core.agent.tools import ToolOutput
from core.agent.verifier import REFUSAL_ANSWER
from core.llm import (
    ChatMessage,
    ChatResponse,
    LLMProviderError,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)
from core.models import ChunkInsert, ConversationMessage
from core.repository import (
    create_file,
    create_workspace,
    replace_chunks,
    set_file_profile,
    set_file_status,
)
from core.retrieval.hybrid import RetrievedChunk
from core.retrieval.tools import PageText
from core.sandbox.runner import (
    SANDBOX_UNAVAILABLE_ANSWER,
    RunPythonResult,
    SandboxUnavailableError,
)


class ScriptedLLM:
    def __init__(self, responses: list[ChatResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[list[ChatMessage], list[ToolDefinition] | None, float]] = []

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ChatResponse:
        del session_id, timeout_seconds
        self.calls.append((list(messages), list(tools) if tools else None, temperature))
        if not self.responses:
            raise AssertionError("ScriptedLLM ran out of responses")
        return self.responses.pop(0)


class RepeatingLLM:
    def __init__(self, response: ChatResponse) -> None:
        self.response = response
        self.calls = 0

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
        self.calls += 1
        return self.response


class FakeToolkit:
    def __init__(self, handler: Callable[[str, dict[str, Any]], ToolOutput]) -> None:
        self.handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> ToolOutput:
        self.calls.append((tool_name, arguments))
        return self.handler(tool_name, arguments)


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def make_chunk(text: str = "Thời hạn thanh toán là 30 ngày.") -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid4(),
        file_id=uuid4(),
        file_name="contract.pdf",
        page_number=3,
        section="Điều 3",
        text=text,
        score=1.0,
    )


def tool_response(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    call_id: str | None = None,
    total_tokens: int = 10,
) -> ChatResponse:
    return ChatResponse(
        content="",
        tool_calls=[
            ToolCall(
                id=call_id or f"call_{uuid4().hex[:8]}",
                name=tool_name,
                arguments=arguments,
            )
        ],
        usage=TokenUsage(
            prompt_tokens=total_tokens, completion_tokens=1, total_tokens=total_tokens
        ),
        finish_reason="tool_calls",
    )


def parallel_tool_response(
    calls: list[tuple[str, str, dict[str, Any]]],
    *,
    total_tokens: int = 10,
) -> ChatResponse:
    return ChatResponse(
        content="",
        tool_calls=[
            ToolCall(id=call_id, name=name, arguments=arguments)
            for call_id, name, arguments in calls
        ],
        usage=TokenUsage(
            prompt_tokens=total_tokens, completion_tokens=1, total_tokens=total_tokens
        ),
        finish_reason="tool_calls",
    )


def assert_all_tool_calls_answered(messages: list[ChatMessage]) -> None:
    answered_ids: list[str] = []
    for message in messages:
        if message.role == "tool":
            assert message.tool_call_id is not None
            answered_ids.append(message.tool_call_id)
    pending_ids = [
        tool_call.id
        for message in messages
        if message.role == "assistant"
        for tool_call in message.tool_calls
    ]
    assert sorted(answered_ids) == sorted(pending_ids)


def test_agent_runs_tool_calls_verifies_and_persists_run_logs(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Agent")
    db_conn.commit()
    chunk = make_chunk()
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn thanh toán"}, total_tokens=15),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
                total_tokens=7,
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is True
    assert result.answer == "Thời hạn thanh toán là 30 ngày [1]."
    assert result.citations == [chunk.chunk_id]
    assert result.artifacts == []
    assert result.limit_reached is False
    assert result.refusal is False
    assert result.total_tokens == 22
    assert result.model_calls == 2
    assert len(result.steps) == 2
    assert toolkit.calls == [("search_documents", {"query": "thời hạn thanh toán"})]
    assert llm.calls[0][2] == 0.0
    assert llm.calls[0][1] is not None
    assert {tool.name for tool in llm.calls[0][1] or []} >= {
        "list_files",
        "search_documents",
        "read_pages",
        "describe_table",
        "run_python",
        "final_answer",
    }
    assert "Không tìm thấy thông tin này" in (llm.calls[0][0][0].content or "")
    system_content = llm.calls[0][0][0].content or ""
    assert "12 lượt gọi công cụ" in system_content
    assert "search_documents một hoặc hai lần" in system_content
    assert "run_python một lần" in system_content
    assert "một chunk cho mỗi ý" in system_content
    tool_messages = [message for message in llm.calls[1][0] if message.role == "tool"]
    assert tool_messages[0].content is not None
    assert tool_messages[0].content.endswith("[Còn 11/12 lượt gọi công cụ]")

    run_row = db_conn.execute(
        "SELECT question, final_answer, verifier_result, total_tokens FROM run_logs WHERE id = %s",
        (result.run_id,),
    ).fetchone()
    assert run_row is not None
    assert run_row["question"] == "Thời hạn thanh toán là bao nhiêu ngày?"
    assert run_row["final_answer"] == result.answer
    verifier_result = run_row["verifier_result"]
    if isinstance(verifier_result, str):
        verifier_result = json.loads(verifier_result)
    assert verifier_result["passed"] is True
    assert run_row["total_tokens"] == 22
    traces = db_conn.execute(
        "SELECT event_type, payload FROM agent_traces WHERE run_id = %s ORDER BY step_index",
        (result.run_id,),
    ).fetchall()
    assert len(traces) >= 4
    assert any(trace["event_type"] == "tool_call" for trace in traces)
    tool_trace = next(trace for trace in traces if trace["event_type"] == "tool_call")
    payload = tool_trace["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["tool_name"] == "search_documents"
    assert "arguments" in payload
    assert "result" in payload


def test_read_pages_passage_ids_are_accepted_as_citations(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Read pages evidence")
    db_conn.commit()
    passage_id = uuid4()
    page = PageText(
        file_id=uuid4(),
        file_name="contract.pdf",
        page_number=3,
        text="Thời hạn thanh toán là 30 ngày.",
        passage_ids=[passage_id],
    )
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([page.model_dump(mode="json")], ensure_ascii=False),
            data=[page],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response(
                "read_pages",
                {"file": "contract.pdf", "page_start": 3, "page_end": 3},
                total_tokens=10,
            ),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(passage_id)],
                    "artifacts": [],
                },
                total_tokens=7,
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is True
    assert result.citations == [passage_id]
    assert toolkit.calls == [
        ("read_pages", {"file": "contract.pdf", "page_start": 3, "page_end": 3})
    ]


def test_search_documents_is_capped_after_two_calls(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Search cap")
    db_conn.commit()
    chunk = make_chunk()
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "lần một"}),
            tool_response("search_documents", {"query": "lần hai"}),
            tool_response("search_documents", {"query": "lần ba"}),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Khách hàng Z có bao nhiêu nhân viên?"
    )

    assert result.verifier_passed is True
    assert result.refusal is True
    assert len([call for call in toolkit.calls if call[0] == "search_documents"]) == 2
    assert all(tool.name != "search_documents" for tool in llm.calls[2][1] or [])
    second_search_message = [message for message in llm.calls[2][0] if message.role == "tool"][-1]
    assert SEARCH_LIMIT_NOTE in (second_search_message.content or "")
    assert result.steps[2].is_error is True
    assert result.steps[2].result == SEARCH_LIMIT_NOTE


def test_run_python_remains_available_after_search_cap(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Search cap mixed")
    db_conn.commit()
    chunk = make_chunk()
    run_id = uuid4()

    def handler(name: str, arguments: dict[str, Any]) -> ToolOutput:
        if name == "search_documents":
            return ToolOutput(
                content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
                data=[chunk],
            )
        result = RunPythonResult(
            run_id=run_id,
            stdout="30\n",
            stderr="",
            exit_code=0,
            timed_out=False,
        )
        return ToolOutput(content=result.model_dump_json(), data=result)

    toolkit = FakeToolkit(handler)
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn"}),
            tool_response("search_documents", {"query": "thanh toán"}),
            tool_response("run_python", {"code": "print(30)"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [str(run_id)],
                },
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is True
    third_call_tools = llm.calls[2][1] or []
    assert all(tool.name != "search_documents" for tool in third_call_tools)
    assert any(tool.name == "run_python" for tool in third_call_tools)
    assert len([call for call in toolkit.calls if call[0] == "run_python"]) == 1


def test_agent_prunes_irrelevant_citation_before_verification(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Prune citations")
    db_conn.commit()
    relevant = make_chunk()
    unrelated = make_chunk("Điều 8. Bảo mật thông tin nội bộ.")
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps(
                [
                    relevant.model_dump(mode="json"),
                    unrelated.model_dump(mode="json"),
                ],
                ensure_ascii=False,
            ),
            data=[relevant, unrelated],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn thanh toán"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1][2].",
                    "citations": [str(relevant.chunk_id), str(unrelated.chunk_id)],
                    "artifacts": [],
                },
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is True
    assert result.citations == [relevant.chunk_id]
    assert result.answer == "Thời hạn thanh toán là 30 ngày [1]."


def test_verifier_sends_answer_back_once_and_accepts_correction(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Agent retry")
    db_conn.commit()
    chunk = make_chunk()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[chunk]))
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn là 45 ngày.",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
            ),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn là 30 ngày.",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is True
    assert result.model_calls == 3
    retry_messages = llm.calls[2][0]
    assert any(
        message.role == "tool" and "45" in (message.content or "") for message in retry_messages
    )


def test_verifier_fails_after_one_retry(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Agent fail")
    db_conn.commit()
    chunk = make_chunk()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[chunk]))
    bad_answer = {
        "answer": "Thời hạn là 45 ngày.",
        "citations": [str(chunk.chunk_id)],
        "artifacts": [],
    }
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn"}),
            tool_response("final_answer", bad_answer),
            tool_response("final_answer", bad_answer),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Thời hạn thanh toán là bao nhiêu ngày?"
    )

    assert result.verifier_passed is False
    assert result.verifier_errors
    assert result.model_calls == 3


def test_refusal_passes_without_citations_or_tools(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Refusal")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]"))
    llm = ScriptedLLM(
        [
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Khách hàng Z có bao nhiêu nhân viên?"
    )

    assert result.verifier_passed is True
    assert result.refusal is True
    assert result.answer == REFUSAL_ANSWER
    assert toolkit.calls == []


def test_tool_call_limit_returns_limit_answer(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Limit")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = RepeatingLLM(tool_response("list_files", {}))

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_tool_calls=12,
    ).run("Liệt kê tệp")

    assert result.limit_reached is True
    assert result.verifier_passed is False
    assert len(toolkit.calls) == 12
    assert llm.calls == 13
    assert result.answer == LIMIT_ANSWER
    assert "giới hạn" in result.answer.lower()
    assert "còn thiếu" in result.answer.lower()


def test_time_limit_returns_limit_answer(db_conn: psycopg.Connection[dict[str, Any]]) -> None:
    workspace = create_workspace(db_conn, "Time limit")
    db_conn.commit()
    clock = FakeClock(0.0)

    def handler(name: str, arguments: dict[str, Any]) -> ToolOutput:
        clock.now = 11.0
        return ToolOutput(content="[]", data=[])

    toolkit = FakeToolkit(handler)
    llm = ScriptedLLM(
        [
            tool_response("list_files", {}),
            tool_response(
                "final_answer",
                {"answer": "Thời hạn là 30 ngày.", "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_seconds=10.0,
        clock=clock,
    ).run("Liệt kê tệp")

    assert result.limit_reached is True
    assert result.verifier_passed is False
    assert result.answer == LIMIT_ANSWER
    assert len(toolkit.calls) == 1
    assert len(llm.calls) == 2
    assert "giới hạn" in result.answer.lower()


def test_limit_fallback_returns_verified_answer(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Limit fallback passes")
    db_conn.commit()
    chunk = make_chunk()
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn thanh toán"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_tool_calls=1,
    ).run("Thời hạn thanh toán là bao nhiêu ngày?")

    assert result.limit_reached is True
    assert result.verifier_passed is True
    assert result.answer == "Thời hạn thanh toán là 30 ngày [1]."
    assert result.citations == [chunk.chunk_id]
    assert result.model_calls == 2
    fallback_messages = llm.calls[1][0]
    assert fallback_messages[-1].role == "user"
    assert "Đã hết lượt gọi công cụ" in (fallback_messages[-1].content or "")
    assert [tool.name for tool in llm.calls[1][1] or []] == ["final_answer"]


def test_limit_fallback_failure_returns_limit_answer(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Limit fallback fails")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            tool_response("list_files", {}),
            tool_response(
                "final_answer",
                {"answer": "Thời hạn là 30 ngày.", "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_tool_calls=1,
    ).run("Thời hạn thanh toán là bao nhiêu ngày?")

    assert result.limit_reached is True
    assert result.verifier_passed is False
    assert result.answer == LIMIT_ANSWER
    assert result.model_calls == 2


def test_limit_in_parallel_batch_answers_skipped_calls(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Limit parallel")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            parallel_tool_response(
                [
                    ("call_1", "list_files", {}),
                    ("call_2", "list_files", {}),
                    ("call_3", "list_files", {}),
                ]
            ),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_tool_calls=1,
    ).run("Liệt kê tệp")

    assert result.limit_reached is True
    assert result.verifier_passed is True
    assert result.answer == REFUSAL_ANSWER
    assert len(toolkit.calls) == 1
    fallback_messages = llm.calls[1][0]
    assert_all_tool_calls_answered(fallback_messages)
    skipped = [
        message
        for message in fallback_messages
        if message.role == "tool" and message.tool_call_id in {"call_2", "call_3"}
    ]
    assert {message.tool_call_id for message in skipped} == {"call_2", "call_3"}
    assert all("Bị bỏ qua" in (message.content or "") for message in skipped)


def test_failed_final_answer_answers_later_parallel_calls(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Final answer parallel")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            parallel_tool_response(
                [
                    (
                        "call_bad",
                        "final_answer",
                        {"answer": "Thời hạn là 45 ngày.", "citations": [], "artifacts": []},
                    ),
                    ("call_extra", "list_files", {}),
                ]
            ),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).run("Thời hạn thanh toán là bao nhiêu ngày?")

    assert result.verifier_passed is True
    assert result.answer == REFUSAL_ANSWER
    assert toolkit.calls == []
    retry_messages = llm.calls[1][0]
    assert_all_tool_calls_answered(retry_messages)
    skipped = next(
        message
        for message in retry_messages
        if message.role == "tool" and message.tool_call_id == "call_extra"
    )
    assert "Bị bỏ qua" in (skipped.content or "")


def test_tool_messages_report_remaining_budget(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Budget")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            tool_response("list_files", {}),
            tool_response("list_files", {}),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).run("Liệt kê tệp")

    assert result.verifier_passed is True
    second_call_tool = next(message for message in llm.calls[1][0] if message.role == "tool")
    third_call_tools = [message for message in llm.calls[2][0] if message.role == "tool"]
    assert second_call_tool.content is not None
    assert second_call_tool.content.endswith("[Còn 11/12 lượt gọi công cụ]")
    assert [message.content for message in third_call_tools] == [
        "[]\n[Còn 11/12 lượt gọi công cụ]",
        "[]\n[Còn 10/12 lượt gọi công cụ]",
    ]


def test_workspace_summary_is_appended_to_system_prompt(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Summary")
    contract = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="customer_contract_an_nhien.pdf",
        file_type="pdf",
        size_bytes=100,
        storage_path="uploads/customer_contract_an_nhien.pdf",
    )
    replace_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=contract.id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Điều 1. Phạm vi hợp đồng",
            ),
            ChunkInsert(
                page_number=2,
                section="Điều 2",
                chunk_index=0,
                content="Điều 2. Chiết khấu theo doanh số",
            ),
        ],
    )
    expenses = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="expenses_2026.csv",
        file_type="csv",
        size_bytes=100,
        storage_path="uploads/expenses_2026.csv",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=expenses.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày", "Số tiền"],
                    "dtypes": {"Ngày": "object", "Số tiền": "object"},
                    "row_count": 600,
                    "sample_rows": [
                        {"Ngày": "02/01/2026", "Số tiền": "1.200.000 đ"},
                        {"Ngày": "2026-01-03", "Số tiền": "1200000"},
                    ],
                    "detected_problems": ["Cột Ngày có nhiều định dạng"],
                    "clean_csv_path": "uploads/clean/expenses_2026_CSV.csv",
                }
            ]
        },
    )
    sales = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="sales_2026.xlsx",
        file_type="xlsx",
        size_bytes=100,
        storage_path="uploads/sales_2026.xlsx",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=sales.id,
        profile={
            "sheets": [
                {
                    "name": "Đơn hàng",
                    "columns": ["Ngày đặt", "Khách hàng", "Mã hàng", "Số lượng", "Đơn giá"],
                    "dtypes": {
                        "Ngày đặt": "datetime64[ns]",
                        "Khách hàng": "object",
                        "Mã hàng": "object",
                        "Số lượng": "int64",
                        "Đơn giá": "int64",
                    },
                    "row_count": 3000,
                    "sample_rows": [{"Ngày đặt": "2026-01-02", "Khách hàng": "An Nhiên"}],
                    "detected_problems": [],
                },
                {
                    "name": "Tồn kho",
                    "columns": ["Mã hàng", "Kho", "Số lượng"],
                    "dtypes": {
                        "Mã hàng": "object",
                        "Kho": "object",
                        "Số lượng": "int64",
                    },
                    "row_count": 80,
                    "sample_rows": [{"Mã hàng": "HH-001", "Kho": "Kho Đà Nẵng"}],
                    "detected_problems": [],
                },
            ]
        },
    )
    for record in (contract, expenses, sales):
        set_file_status(
            db_conn,
            workspace_id=workspace.id,
            file_id=record.id,
            status="ready",
        )
    db_conn.commit()

    summary = build_workspace_summary(db_conn, workspace.id)
    assert summary is not None
    assert "customer_contract_an_nhien.pdf (pdf, 2 trang)" in summary
    assert "/data/clean/expenses_2026_CSV.csv" in summary
    assert "Cột Ngày có nhiều định dạng" in summary
    assert "Số tiền (object)" in summary
    assert '{"Ngày": "02/01/2026", "Số tiền": "1.200.000 đ"}' in summary
    assert "sales_2026.xlsx (xlsx)" in summary
    assert "Sheet 'Đơn hàng': 3000 dòng" in summary
    assert "Sheet 'Tồn kho': 80 dòng" in summary

    llm = ScriptedLLM(
        [
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )
        ]
    )
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]"))
    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        workspace_summary=summary,
    ).run("Liệt kê tệp")
    assert result.verifier_passed is True

    system_message = llm.calls[0][0][0].content or ""
    for expected in (
        "customer_contract_an_nhien.pdf",
        "expenses_2026.csv",
        "sales_2026.xlsx",
        "Ngày",
        "Số tiền",
        "Ngày đặt",
        "Khách hàng",
        "Mã hàng",
        "Số lượng",
        "Đơn giá",
        "Kho",
    ):
        assert expected in system_message
    assert "/data/expenses_2026.csv" not in system_message


def test_final_answer_does_not_count_toward_tool_call_limit(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Final answer budget")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            tool_response(
                "final_answer",
                {"answer": "Thời hạn là 45 ngày.", "citations": [], "artifacts": []},
            ),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_tool_calls=1,
    ).run("Thời hạn thanh toán là bao nhiêu ngày?")

    assert result.verifier_passed is True
    assert result.limit_reached is False
    assert result.answer == REFUSAL_ANSWER
    assert result.model_calls == 2
    assert len(llm.calls[1][1] or []) > 1


def test_run_python_retry_is_allowed_and_artifact_verifies(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Python retry")
    db_conn.commit()
    success_run_id = uuid4()

    def handler(name: str, arguments: dict[str, Any]) -> ToolOutput:
        if arguments["code"] == "bad":
            result = RunPythonResult(
                run_id=uuid4(),
                stdout="",
                stderr="ValueError: bad code",
                exit_code=1,
                timed_out=False,
            )
            return ToolOutput(content=result.model_dump_json(), data=result)
        result = RunPythonResult(
            run_id=success_run_id,
            stdout="3136217000\n",
            stderr="",
            exit_code=0,
            timed_out=False,
        )
        return ToolOutput(content=result.model_dump_json(), data=result)

    toolkit = FakeToolkit(handler)
    llm = ScriptedLLM(
        [
            tool_response("run_python", {"code": "bad"}),
            tool_response("run_python", {"code": "good"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Doanh thu là 3.136.217.000 đồng.",
                    "citations": [],
                    "artifacts": [str(success_run_id)],
                },
            ),
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Tổng doanh thu là bao nhiêu?"
    )

    assert result.verifier_passed is True
    assert result.artifacts == [success_run_id]
    assert len([call for call in toolkit.calls if call[0] == "run_python"]) == 2


def _history_message(role: Literal["user", "assistant"], content: str) -> ConversationMessage:
    return ConversationMessage(
        id=uuid4(),
        conversation_id=uuid4(),
        workspace_id=uuid4(),
        role=role,
        content=content,
        citations=[],
        artifacts=[],
        created_at=datetime.now(UTC),
    )


def test_build_history_keeps_last_six_answered_messages_and_truncates() -> None:
    messages = [
        _history_message("user", "u0"),
        _history_message("assistant", "a0"),
        _history_message("user", "x" * 1500),
        _history_message("assistant", "a1"),
        _history_message("user", "u2"),
        _history_message("assistant", "a2"),
        _history_message("user", "unanswered"),
    ]

    history = build_history_messages(messages)

    assert [message.role for message in history] == ["user", "assistant", "user", "assistant"]
    assert history[0].content == "x" * 1000
    assert history[1].content == "a1"
    assert history[2].content == "u2"
    assert history[3].content == "a2"
    assert all("unanswered" not in (message.content or "") for message in history)
    assert all("u0" not in (message.content or "") for message in history)


def test_agent_places_history_between_system_prompt_and_new_question(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "History agent")
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")
    db_conn.commit()
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn thanh toán"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
            ),
        ]
    )
    history = [
        ChatMessage(role="user", content="Khách hàng ký hợp đồng nào?"),
        ChatMessage(role="assistant", content="Hợp đồng An Nhiên."),
    ]

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        history=history,
        today=date(2026, 12, 26),
    ).run("Thời hạn thanh toán là bao nhiêu ngày?")

    assert result.verifier_passed is True
    sent = llm.calls[0][0]
    assert [message.role for message in sent] == ["system", "user", "assistant", "user"]
    assert sent[1].content == "Khách hàng ký hợp đồng nào?"
    assert sent[2].content == "Hợp đồng An Nhiên."
    assert sent[3].content == "Thời hạn thanh toán là bao nhiêu ngày?"
    assert "Lịch sử hội thoại chỉ để hiểu câu hỏi" in (sent[0].content or "")
    assert "26/12/2026" in (sent[0].content or "")


def test_agent_checker_rejects_number_only_from_history(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "History evidence")
    db_conn.commit()
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    failing_answer = tool_response(
        "final_answer",
        {
            "answer": "Giá sản phẩm là 500.000 đồng [1].",
            "citations": [str(chunk.chunk_id)],
            "artifacts": [],
        },
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "giá sản phẩm"}),
            failing_answer,
            failing_answer,
        ]
    )
    history = [
        ChatMessage(role="user", content="Giá sản phẩm là bao nhiêu?"),
        ChatMessage(role="assistant", content="Giá sản phẩm là 500.000 đồng."),
    ]

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        history=history,
    ).run("Nhắc lại giá sản phẩm?")

    assert result.verifier_passed is False
    assert any("500" in error for error in result.verifier_errors)


def test_agent_passes_remaining_time_to_provider(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Timeout forwarding")
    db_conn.commit()

    class RecordingLLM:
        def __init__(self) -> None:
            self.timeouts: list[float | None] = []

        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            timeout_seconds: float | None = None,
        ) -> ChatResponse:
            del messages, tools, temperature, session_id
            self.timeouts.append(timeout_seconds)
            return tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )

    llm = RecordingLLM()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]"))
    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
        max_seconds=12.0,
        clock=FakeClock(0.0),
    ).run("Thời hạn là bao nhiêu?")

    assert result.verifier_passed is True
    assert llm.timeouts == [12.0]


def test_agent_stream_yields_status_before_model_and_tool_calls(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Status stream")
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")
    db_conn.commit()
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("search_documents", {"query": "thời hạn thanh toán"}),
            tool_response(
                "final_answer",
                {
                    "answer": "Thời hạn thanh toán là 30 ngày [1].",
                    "citations": [str(chunk.chunk_id)],
                    "artifacts": [],
                },
            ),
        ]
    )
    stream = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).stream("Thời hạn thanh toán là bao nhiêu ngày?")

    assert next(stream) == STATUS_SEARCHING
    assert llm.calls == []
    assert toolkit.calls == []

    assert next(stream) == STATUS_SEARCHING
    assert len(llm.calls) == 1
    assert toolkit.calls == []

    assert next(stream) == STATUS_SYNTHESIZING
    assert len(llm.calls) == 1
    assert len(toolkit.calls) == 1

    assert next(stream) == STATUS_VERIFYING
    assert len(llm.calls) == 2

    final = next(stream)
    assert isinstance(final, AgentRunResult)
    assert final.verifier_passed is True


def test_agent_returns_malformed_tool_arguments_as_tool_error(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Malformed tool call")
    db_conn.commit()
    toolkit = FakeToolkit(lambda name, arguments: ToolOutput(content="[]", data=[]))
    llm = ScriptedLLM(
        [
            ChatResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_bad",
                        name="search_documents",
                        arguments={},
                        arguments_error="invalid JSON",
                    )
                ],
                usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
                finish_reason="tool_calls",
            ),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).run("Tra cứu thời hạn")

    assert result.verifier_passed is True
    assert toolkit.calls == []
    second_call_messages = llm.calls[1][0]
    tool_messages = [message for message in second_call_messages if message.role == "tool"]
    assert tool_messages
    assert tool_messages[-1].content is not None
    assert "tham số không hợp lệ" in tool_messages[-1].content
    assert "invalid JSON" in tool_messages[-1].content


def test_agent_stops_with_sandbox_message_on_exit_125(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Sandbox missing")
    db_conn.commit()
    result_data = RunPythonResult(
        run_id=uuid4(),
        stdout="",
        stderr="Cannot connect to the Docker daemon",
        exit_code=125,
        timed_out=False,
    )
    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=result_data.model_dump_json(),
            data=result_data,
        )
    )
    llm = ScriptedLLM(
        [
            tool_response("run_python", {"code": "print(1)"}),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).run("Tính doanh thu")

    assert result.answer == SANDBOX_UNAVAILABLE_ANSWER
    assert result.verifier_passed is False
    assert len(llm.calls) == 1


def test_agent_stops_with_sandbox_message_when_runner_oserror(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Sandbox OSError")
    db_conn.commit()

    def handler(name: str, arguments: dict[str, Any]) -> ToolOutput:
        raise SandboxUnavailableError(SANDBOX_UNAVAILABLE_ANSWER)

    toolkit = FakeToolkit(handler)
    llm = ScriptedLLM(
        [
            tool_response("run_python", {"code": "print(1)"}),
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            ),
        ]
    )

    result = Agent(
        llm=llm,
        toolkit=toolkit,
        conn=db_conn,
        workspace_id=workspace.id,
    ).run("Tính doanh thu")

    assert result.answer == SANDBOX_UNAVAILABLE_ANSWER
    assert len(llm.calls) == 1


def test_provider_failure_finishes_run_log_and_keeps_traces(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Provider failure")
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")
    db_conn.commit()

    class FailingLLM:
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
                return tool_response("search_documents", {"query": "thời hạn"})
            raise LLMProviderError("provider down")

    toolkit = FakeToolkit(
        lambda name, arguments: ToolOutput(
            content=json.dumps([chunk.model_dump(mode="json")], ensure_ascii=False),
            data=[chunk],
        )
    )
    llm = FailingLLM()

    with pytest.raises(LLMProviderError, match="provider down"):
        Agent(
            llm=llm,
            toolkit=toolkit,
            conn=db_conn,
            workspace_id=workspace.id,
        ).run("Thời hạn là bao nhiêu ngày?")

    assert llm.calls == 2
    run_row = db_conn.execute(
        "SELECT final_answer, verifier_result FROM run_logs WHERE workspace_id = %s",
        (workspace.id,),
    ).fetchone()
    assert run_row is not None
    assert run_row["final_answer"] == PROVIDER_FAILURE_ANSWER
    assert run_row["verifier_result"]["errors"] == ["provider_error"]
    events = [
        row["event_type"]
        for row in db_conn.execute(
            "SELECT event_type FROM agent_traces WHERE workspace_id = %s ORDER BY step_index",
            (workspace.id,),
        ).fetchall()
    ]
    assert "tool_call" in events
    assert "provider_error" in events


def test_run_python_blocks_after_four_failed_attempts(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Python limit")
    db_conn.commit()
    executed = 0

    def handler(name: str, arguments: dict[str, Any]) -> ToolOutput:
        nonlocal executed
        executed += 1
        result = RunPythonResult(
            run_id=uuid4(),
            stdout="",
            stderr="ValueError: bad code",
            exit_code=1,
            timed_out=False,
        )
        return ToolOutput(content=result.model_dump_json(), data=result)

    toolkit = FakeToolkit(handler)
    llm = ScriptedLLM(
        [tool_response("run_python", {"code": f"bad {index}"}) for index in range(5)]
        + [
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )
        ]
    )

    result = Agent(llm=llm, toolkit=toolkit, conn=db_conn, workspace_id=workspace.id).run(
        "Tính toán giúp tôi"
    )

    assert executed == 4
    assert len([call for call in toolkit.calls if call[0] == "run_python"]) == 4
    assert result.verifier_passed is True
    assert result.model_calls == 6
