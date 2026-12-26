from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from core.llm import (
    ChatMessage,
    ChatResponse,
    EmbeddingResponse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)
from core.sandbox.runner import RunPythonResult

DEFAULT_TEST_PASSWORD = "mat-khau-du-8"


class ScriptedLLM:
    def __init__(
        self,
        responses: list[ChatResponse],
        *,
        chat_model: str | None = None,
        cheap_model: str | None = None,
    ) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.message_batches: list[list[ChatMessage]] = []
        self.chat_model = chat_model
        self.cheap_model = cheap_model
        self.models: list[str | None] = []

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ChatResponse:
        self.message_batches.append(list(messages))
        del tools, temperature, session_id, timeout_seconds
        self.calls += 1
        self.models.append(model)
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


def signup_user(
    client: TestClient,
    *,
    email: str,
    password: str = DEFAULT_TEST_PASSWORD,
) -> dict[str, Any]:
    response = client.post(
        "/auth/signup",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data


def login_user(
    client: TestClient,
    *,
    email: str,
    password: str = DEFAULT_TEST_PASSWORD,
) -> dict[str, Any]:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data
