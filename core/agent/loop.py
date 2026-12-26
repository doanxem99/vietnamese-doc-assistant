from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from core.agent.prompts import system_prompt_with_workspace, verifier_retry_message, vietnam_today
from core.agent.routing import RoutingDecision
from core.agent.self_check import prune_citations, self_check_answer
from core.agent.tools import TOOL_DEFINITIONS, AgentToolkit, ToolOutput, is_search_result_list
from core.agent.verifier import REFUSAL_ANSWER, VerifierResult
from core.llm import ChatMessage, LLMClient, LLMProviderError, ToolCall
from core.models import ConversationMessage
from core.repository import append_agent_trace, create_run_log, finish_run_log
from core.retrieval.hybrid import RetrievedChunk
from core.retrieval.tools import PageText
from core.sandbox.runner import (
    SANDBOX_UNAVAILABLE_ANSWER,
    RunPythonResult,
    SandboxUnavailableError,
)

MAX_TOOL_CALLS = 12
MAX_SEARCH_CALLS = 2
MAX_SECONDS = 120.0
MAX_RUN_PYTHON_RETRIES = 3
MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CHARS = 1000
STATUS_SEARCHING = "Đang tìm trong tài liệu"
STATUS_CALCULATING = "Đang tính toán"
STATUS_VERIFYING = "Đang kiểm chứng câu trả lời"
STATUS_SYNTHESIZING = "Đang tổng hợp câu trả lời"
PROVIDER_FAILURE_ANSWER = "Không thể kết nối mô hình. Vui lòng thử lại."
SEARCH_LIMIT_NOTE = (
    "Đã đủ lượt search_documents. Hãy gọi final_answer ngay với kết quả đã có hoặc câu từ chối."
)
LIMIT_ANSWER = (
    "Đã đạt giới hạn xử lý. Những thông tin đã kiểm chứng là chưa đủ; "
    "phần còn thiếu chưa được xác minh."
)
LIMIT_FINAL_PROMPT = (
    "Đã hết lượt gọi công cụ. Hãy gọi final_answer ngay với các kết quả đã kiểm chứng "
    "và nêu rõ phần còn thiếu."
)
SKIPPED_TOOL_RESULT = "Bị bỏ qua: đã hết lượt gọi công cụ."


class AgentStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_index: int
    tool_name: str
    arguments: dict[str, Any]
    result: str
    is_error: bool = False


class AgentRunResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    answer: str
    citations: list[UUID] = Field(default_factory=list)
    artifacts: list[UUID] = Field(default_factory=list)
    verifier_passed: bool
    verifier_errors: list[str] = Field(default_factory=list)
    limit_reached: bool = False
    refusal: bool = False
    steps: list[AgentStep] = Field(default_factory=list)
    total_tokens: int = 0
    cost_usd: float | None = None
    total_seconds: float = 0.0
    model_calls: int = 0
    routing_decision: RoutingDecision | None = None


def _parse_uuid_list(value: Any, label: str) -> tuple[list[UUID], list[str]]:
    if value is None:
        return [], []
    if not isinstance(value, list):
        return [], [f"{label} phải là một danh sách."]
    ids: list[UUID] = []
    errors: list[str] = []
    for item in value:
        if isinstance(item, UUID):
            ids.append(item)
        elif isinstance(item, str):
            try:
                ids.append(UUID(item))
            except ValueError:
                errors.append(f"{label} không hợp lệ: {item}")
        else:
            errors.append(f"{label} không hợp lệ: {item!r}")
    return ids, errors


def build_history_messages(
    messages: Sequence[ConversationMessage],
    *,
    max_messages: int = MAX_HISTORY_MESSAGES,
    max_chars: int = MAX_HISTORY_CHARS,
) -> list[ChatMessage]:
    recent = list(messages[-max_messages:])
    history: list[ChatMessage] = []
    index = 0
    while index < len(recent):
        message = recent[index]
        if message.role == "user" and (
            index + 1 < len(recent)
            and recent[index + 1].role == "assistant"
            and recent[index + 1].content.strip()
        ):
            history.append(ChatMessage(role="user", content=message.content[:max_chars]))
            history.append(
                ChatMessage(
                    role="assistant",
                    content=recent[index + 1].content[:max_chars],
                )
            )
            index += 2
            continue
        index += 1
    return history


class Agent:
    def __init__(
        self,
        *,
        llm: LLMClient,
        toolkit: AgentToolkit,
        conn: psycopg.Connection[Any],
        workspace_id: UUID,
        conversation_id: UUID | None = None,
        workspace_summary: str | None = None,
        history: Sequence[ChatMessage] = (),
        today: date | None = None,
        max_tool_calls: int = MAX_TOOL_CALLS,
        max_search_calls: int = MAX_SEARCH_CALLS,
        max_seconds: float = MAX_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        routing_decision: RoutingDecision | None = None,
    ) -> None:
        self._llm = llm
        self._toolkit = toolkit
        self._conn = conn
        self._workspace_id = workspace_id
        self._conversation_id = conversation_id
        self._workspace_summary = workspace_summary
        self._history = list(history)
        self._today = today or vietnam_today()
        self._max_tool_calls = max_tool_calls
        self._max_search_calls = max_search_calls
        self._max_seconds = max_seconds
        self._clock = clock
        self._routing_decision = routing_decision

    def run(self, question: str) -> AgentRunResult:
        for event in self.stream(question):
            if isinstance(event, AgentRunResult):
                return event
        raise RuntimeError("Agent stream ended without a result")

    def stream(self, question: str) -> Iterator[str | AgentRunResult]:
        run_id = uuid4()
        started_at = self._clock()
        create_run_log(
            self._conn,
            run_id=run_id,
            workspace_id=self._workspace_id,
            question=question,
            conversation_id=self._conversation_id,
            model=self._routing_decision.model if self._routing_decision is not None else None,
            routing_decision=(
                self._routing_decision.model_dump(mode="json")
                if self._routing_decision is not None
                else None
            ),
        )
        self._conn.commit()

        steps: list[AgentStep] = []
        trace_index = 0
        seen_chunks: dict[UUID, RetrievedChunk] = {}
        run_python_outputs: list[str] = []
        run_python_run_ids: list[UUID] = []
        total_tokens = 0
        total_cost = 0.0
        cost_seen = False
        model_calls = 0
        tool_call_count = 0
        search_call_count = 0
        verifier_attempts = 0
        failed_python_streak = 0
        history_messages = [
            ChatMessage(
                role=message.role,
                content=(message.content or "")[:MAX_HISTORY_CHARS],
            )
            for message in self._history
            if message.role in ("user", "assistant") and (message.content or "").strip()
        ]
        messages: list[ChatMessage] = [
            ChatMessage(
                role="system",
                content=system_prompt_with_workspace(self._workspace_summary, today=self._today),
            ),
            *history_messages,
            ChatMessage(role="user", content=question),
        ]

        def trace(event_type: str, payload: dict[str, Any]) -> None:
            nonlocal trace_index
            append_agent_trace(
                self._conn,
                run_id=run_id,
                workspace_id=self._workspace_id,
                step_index=trace_index,
                event_type=event_type,
                payload=payload,
            )
            self._conn.commit()
            trace_index += 1

        def remaining_seconds() -> float:
            return max(0.0, self._max_seconds - (self._clock() - started_at))

        def chat_with_guard(
            chat_messages: list[ChatMessage],
            *,
            tools: list[Any] | None,
        ) -> Any:
            try:
                return self._llm.chat(
                    chat_messages,
                    tools=tools,
                    temperature=0.0,
                    timeout_seconds=remaining_seconds(),
                )
            except LLMProviderError:
                elapsed = round(self._clock() - started_at, 3)
                trace("provider_error", {"elapsed_seconds": elapsed})
                finish_run_log(
                    self._conn,
                    run_id=run_id,
                    workspace_id=self._workspace_id,
                    final_answer=PROVIDER_FAILURE_ANSWER,
                    verifier_result={
                        "passed": False,
                        "errors": ["provider_error"],
                        "limit_reached": False,
                    },
                    total_tokens=total_tokens,
                    cost_usd=total_cost if cost_seen else None,
                    total_seconds=elapsed,
                )
                self._conn.commit()
                raise

        def finish(
            answer: str,
            citations: list[UUID],
            artifacts: list[UUID],
            verifier: VerifierResult,
            *,
            limit_reached: bool = False,
        ) -> AgentRunResult:
            elapsed = round(self._clock() - started_at, 3)
            verifier_payload = {
                "passed": verifier.passed,
                "errors": verifier.errors,
                "limit_reached": limit_reached,
            }
            trace(
                "verifier",
                {
                    "attempt": verifier_attempts,
                    "passed": verifier.passed,
                    "errors": verifier.errors,
                    "limit_reached": limit_reached,
                },
            )
            finish_run_log(
                self._conn,
                run_id=run_id,
                workspace_id=self._workspace_id,
                final_answer=answer,
                verifier_result=verifier_payload,
                total_tokens=total_tokens,
                cost_usd=total_cost if cost_seen else None,
                total_seconds=elapsed,
            )
            self._conn.commit()
            return AgentRunResult(
                run_id=run_id,
                answer=answer,
                citations=citations,
                artifacts=artifacts,
                verifier_passed=verifier.passed,
                verifier_errors=verifier.errors,
                limit_reached=limit_reached,
                refusal=answer.strip() == REFUSAL_ANSWER,
                steps=steps,
                total_tokens=total_tokens,
                cost_usd=total_cost if cost_seen else None,
                total_seconds=elapsed,
                model_calls=model_calls,
                routing_decision=self._routing_decision,
            )

        def limit_result(reason: str) -> AgentRunResult:
            return finish(
                LIMIT_ANSWER,
                [],
                [],
                VerifierResult(passed=False, errors=[reason]),
                limit_reached=True,
            )

        final_answer_tools = [
            definition for definition in TOOL_DEFINITIONS if definition.name == "final_answer"
        ]
        search_limited_tools = [
            definition for definition in TOOL_DEFINITIONS if definition.name != "search_documents"
        ]

        def parse_final_answer(
            tool_call: ToolCall,
        ) -> tuple[str, list[UUID], list[UUID], list[str]]:
            arguments = tool_call.arguments
            raw_answer = arguments.get("answer")
            answer_text = raw_answer.strip() if isinstance(raw_answer, str) else ""
            citations, citation_errors = _parse_uuid_list(
                arguments.get("citations", []),
                "Trích dẫn",
            )
            artifacts, artifact_errors = _parse_uuid_list(
                arguments.get("artifacts", []),
                "Artifact",
            )
            return answer_text, citations, artifacts, [*citation_errors, *artifact_errors]

        def limit_fallback(reason: str) -> AgentRunResult:
            nonlocal total_tokens, total_cost, cost_seen, model_calls, verifier_attempts
            messages.append(ChatMessage(role="user", content=LIMIT_FINAL_PROMPT))
            response = chat_with_guard(messages, tools=final_answer_tools)
            model_calls += 1
            usage = response.usage
            total_tokens += usage.total_tokens
            if usage.cost_usd is not None:
                total_cost += usage.cost_usd
                cost_seen = True
            trace(
                "llm_call",
                {
                    "model": response.model,
                    "finish_reason": response.finish_reason,
                    "usage": usage.model_dump(mode="json"),
                    "tool_calls": [call.model_dump(mode="json") for call in response.tool_calls],
                    "content": (response.content or "")[:500],
                },
            )
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=response.tool_calls,
                )
            )
            citations: list[UUID] = []
            artifacts: list[UUID] = []
            if response.tool_calls:
                if len(response.tool_calls) != 1 or response.tool_calls[0].name != "final_answer":
                    return limit_result(reason)
                tool_call = response.tool_calls[0]
                answer_text, citations, artifacts, extra_errors = parse_final_answer(tool_call)
                answer_text, citations = prune_citations(answer_text, citations, seen_chunks)
                step_arguments = {
                    **tool_call.arguments,
                    "answer": answer_text,
                    "citations": [str(citation) for citation in citations],
                }
            else:
                answer_text = (response.content or "").strip()
                extra_errors = []
                step_arguments = {"answer": answer_text, "citations": [], "artifacts": []}
            verifier_attempts += 1
            verifier = self_check_answer(
                answer=answer_text,
                citations=citations,
                artifacts=artifacts,
                seen_chunks=seen_chunks,
                run_python_outputs=run_python_outputs,
                run_python_run_ids=run_python_run_ids,
                question=question,
                extra_errors=extra_errors,
                today=self._today,
            )
            step_result = json.dumps(
                {"passed": verifier.passed, "errors": verifier.errors},
                ensure_ascii=False,
            )
            steps.append(
                AgentStep(
                    step_index=len(steps),
                    tool_name="final_answer",
                    arguments=step_arguments,
                    result=step_result,
                    is_error=not verifier.passed,
                )
            )
            trace(
                "tool_call",
                {
                    "tool_name": "final_answer",
                    "arguments": step_arguments,
                    "result": step_result,
                    "is_error": not verifier.passed,
                },
            )
            if verifier.passed:
                return finish(answer_text, citations, artifacts, verifier, limit_reached=True)
            return limit_result(reason)

        def with_budget(content: str) -> str:
            remaining = max(0, self._max_tool_calls - tool_call_count)
            note = f"[Còn {remaining}/{self._max_tool_calls} lượt gọi công cụ]"
            return f"{content}\n{note}" if content else note

        while True:
            if self._clock() - started_at >= self._max_seconds:
                yield STATUS_SYNTHESIZING
                yield limit_fallback("Đã đạt giới hạn thời gian xử lý.")
                return
            if tool_call_count >= self._max_tool_calls:
                yield STATUS_SYNTHESIZING
                yield limit_fallback("Đã đạt giới hạn số lần gọi công cụ.")
                return

            available_tools = (
                search_limited_tools
                if search_call_count >= self._max_search_calls
                else TOOL_DEFINITIONS
            )
            yield STATUS_SYNTHESIZING if steps else STATUS_SEARCHING
            response = chat_with_guard(messages, tools=available_tools)
            model_calls += 1
            usage = response.usage
            total_tokens += usage.total_tokens
            if usage.cost_usd is not None:
                total_cost += usage.cost_usd
                cost_seen = True
            trace(
                "llm_call",
                {
                    "model": response.model,
                    "finish_reason": response.finish_reason,
                    "usage": usage.model_dump(mode="json"),
                    "tool_calls": [call.model_dump(mode="json") for call in response.tool_calls],
                    "content": response.content[:500],
                },
            )
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=response.tool_calls,
                )
            )

            if not response.tool_calls:
                answer_text = response.content.strip()
                verifier_attempts += 1
                verifier = self_check_answer(
                    answer=answer_text,
                    citations=[],
                    artifacts=[],
                    seen_chunks=seen_chunks,
                    run_python_outputs=run_python_outputs,
                    run_python_run_ids=run_python_run_ids,
                    question=question,
                    today=self._today,
                )
                step_result = json.dumps(
                    {"passed": verifier.passed, "errors": verifier.errors},
                    ensure_ascii=False,
                )
                steps.append(
                    AgentStep(
                        step_index=len(steps),
                        tool_name="final_answer",
                        arguments={"answer": answer_text, "citations": [], "artifacts": []},
                        result=step_result,
                        is_error=not verifier.passed,
                    )
                )
                trace(
                    "tool_call",
                    {
                        "tool_name": "final_answer",
                        "arguments": {"answer": answer_text, "citations": [], "artifacts": []},
                        "result": step_result,
                        "is_error": not verifier.passed,
                    },
                )
                if verifier.passed or verifier_attempts > 1:
                    yield finish(answer_text, [], [], verifier)
                    return
                messages.append(
                    ChatMessage(role="user", content=verifier_retry_message(verifier.errors))
                )
                continue

            tool_calls = response.tool_calls
            for tool_index, tool_call in enumerate(tool_calls):
                if tool_call.name == "run_python":
                    yield STATUS_CALCULATING
                elif tool_call.name == "final_answer":
                    yield STATUS_VERIFYING
                else:
                    yield STATUS_SEARCHING
                if tool_call.arguments_error is not None:
                    error_text = (
                        f"Lỗi công cụ {tool_call.name}: tham số không hợp lệ "
                        f"({tool_call.arguments_error}). Hãy gửi lại lời gọi công cụ "
                        "với JSON hợp lệ."
                    )
                    steps.append(
                        AgentStep(
                            step_index=len(steps),
                            tool_name=tool_call.name,
                            arguments=tool_call.arguments,
                            result=error_text,
                            is_error=True,
                        )
                    )
                    trace(
                        "tool_call",
                        {
                            "tool_name": tool_call.name,
                            "arguments": tool_call.arguments,
                            "result": error_text,
                            "is_error": True,
                        },
                    )
                    messages.append(
                        ChatMessage(
                            role="tool",
                            tool_call_id=tool_call.id,
                            content=with_budget(error_text),
                        )
                    )
                    continue
                if tool_call.name == "final_answer":
                    answer_text, citations, artifacts, extra_errors = parse_final_answer(tool_call)
                    answer_text, citations = prune_citations(answer_text, citations, seen_chunks)
                    arguments = {
                        **tool_call.arguments,
                        "answer": answer_text,
                        "citations": [str(citation) for citation in citations],
                    }
                    verifier_attempts += 1
                    verifier = self_check_answer(
                        answer=answer_text,
                        citations=citations,
                        artifacts=artifacts,
                        seen_chunks=seen_chunks,
                        run_python_outputs=run_python_outputs,
                        run_python_run_ids=run_python_run_ids,
                        question=question,
                        extra_errors=extra_errors,
                        today=self._today,
                    )
                    step_result = json.dumps(
                        {"passed": verifier.passed, "errors": verifier.errors},
                        ensure_ascii=False,
                    )
                    steps.append(
                        AgentStep(
                            step_index=len(steps),
                            tool_name="final_answer",
                            arguments=arguments,
                            result=step_result,
                            is_error=not verifier.passed,
                        )
                    )
                    trace(
                        "tool_call",
                        {
                            "tool_name": "final_answer",
                            "arguments": arguments,
                            "result": step_result,
                            "is_error": not verifier.passed,
                        },
                    )
                    if verifier.passed or verifier_attempts > 1:
                        yield finish(answer_text, citations, artifacts, verifier)
                        return
                    messages.append(
                        ChatMessage(
                            role="tool",
                            tool_call_id=tool_call.id,
                            content=with_budget(verifier_retry_message(verifier.errors)),
                        )
                    )
                    for skipped_call in tool_calls[tool_index + 1 :]:
                        messages.append(
                            ChatMessage(
                                role="tool",
                                tool_call_id=skipped_call.id,
                                content=with_budget(SKIPPED_TOOL_RESULT),
                            )
                        )
                    break

                if tool_call_count >= self._max_tool_calls:
                    for skipped_call in tool_calls[tool_index:]:
                        messages.append(
                            ChatMessage(
                                role="tool",
                                tool_call_id=skipped_call.id,
                                content=with_budget(SKIPPED_TOOL_RESULT),
                            )
                        )
                    yield STATUS_SYNTHESIZING
                    yield limit_fallback("Đã đạt giới hạn số lần gọi công cụ.")
                    return
                tool_call_count += 1

                executed_search = False
                if tool_call.name == "search_documents" and (
                    search_call_count >= self._max_search_calls
                ):
                    output = ToolOutput(content=SEARCH_LIMIT_NOTE, is_error=True)
                elif (
                    tool_call.name == "run_python" and failed_python_streak > MAX_RUN_PYTHON_RETRIES
                ):
                    output = ToolOutput(
                        content=(
                            "run_python đã thất bại quá số lần thử lại cho phép (3 lần). "
                            "Hãy trả lời bằng những gì đã kiểm chứng."
                        ),
                        is_error=True,
                    )
                else:
                    if tool_call.name == "search_documents":
                        search_call_count += 1
                        executed_search = True
                    try:
                        output = self._toolkit.execute(tool_call.name, tool_call.arguments)
                    except (SandboxUnavailableError, OSError) as exc:
                        if tool_call.name != "run_python":
                            raise
                        failure_text = str(exc) or SANDBOX_UNAVAILABLE_ANSWER
                        steps.append(
                            AgentStep(
                                step_index=len(steps),
                                tool_name=tool_call.name,
                                arguments=tool_call.arguments,
                                result=failure_text,
                                is_error=True,
                            )
                        )
                        trace(
                            "tool_call",
                            {
                                "tool_name": tool_call.name,
                                "arguments": tool_call.arguments,
                                "result": failure_text,
                                "is_error": True,
                            },
                        )
                        yield finish(
                            SANDBOX_UNAVAILABLE_ANSWER,
                            [],
                            [],
                            VerifierResult(
                                passed=False,
                                errors=[SANDBOX_UNAVAILABLE_ANSWER],
                            ),
                        )
                        return
                    if (
                        tool_call.name == "run_python"
                        and isinstance(output.data, RunPythonResult)
                        and output.data.exit_code == 125
                    ):
                        yield finish(
                            SANDBOX_UNAVAILABLE_ANSWER,
                            [],
                            [],
                            VerifierResult(
                                passed=False,
                                errors=[SANDBOX_UNAVAILABLE_ANSWER],
                            ),
                        )
                        return

                if tool_call.name == "search_documents" and is_search_result_list(output.data):
                    for chunk in output.data:
                        seen_chunks[chunk.chunk_id] = chunk
                if tool_call.name == "read_pages" and isinstance(output.data, list):
                    for page in output.data:
                        if not isinstance(page, PageText):
                            continue
                        for passage_id in page.passage_ids:
                            seen_chunks[passage_id] = RetrievedChunk(
                                chunk_id=passage_id,
                                file_id=page.file_id,
                                file_name=page.file_name,
                                page_number=page.page_number,
                                section=None,
                                text=page.text,
                                score=0.0,
                                needs_ocr=page.needs_ocr,
                            )

                if tool_call.name == "run_python":
                    if isinstance(output.data, RunPythonResult):
                        if output.data.exit_code == 0 and not output.data.timed_out:
                            run_python_run_ids.append(output.data.run_id)
                            run_python_outputs.append(output.data.stdout)
                            failed_python_streak = 0
                        else:
                            failed_python_streak += 1
                    else:
                        failed_python_streak += 1

                steps.append(
                    AgentStep(
                        step_index=len(steps),
                        tool_name=tool_call.name,
                        arguments=tool_call.arguments,
                        result=output.content,
                        is_error=output.is_error,
                    )
                )
                trace(
                    "tool_call",
                    {
                        "tool_name": tool_call.name,
                        "arguments": tool_call.arguments,
                        "result": output.content,
                        "is_error": output.is_error,
                    },
                )
                content = output.content
                if executed_search and search_call_count >= self._max_search_calls:
                    content = f"{content}\n{SEARCH_LIMIT_NOTE}" if content else SEARCH_LIMIT_NOTE
                messages.append(
                    ChatMessage(
                        role="tool",
                        tool_call_id=tool_call.id,
                        content=with_budget(content),
                    )
                )
