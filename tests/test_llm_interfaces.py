import json
from collections.abc import Callable

import httpx2
import pytest

from core.llm import (
    ChatMessage,
    Embedder,
    LLMClient,
    LLMProviderError,
    OpenCodeGoClient,
    OpenCodeGoConfig,
    ToolDefinition,
)


def make_config(**overrides: object) -> OpenCodeGoConfig:
    values: dict[str, object] = {
        "api_key": "oc_sk_super_secret",
        "base_url": "https://example.test/go",
        "chat_model": "deepseek-v4.1-flash",
        "embedding_model": "text-embedding-3-small",
        "timeout_seconds": 5.0,
        "max_retries": 2,
        "backoff_seconds": 0.5,
    }
    values.update(overrides)
    return OpenCodeGoConfig(**values)  # type: ignore[arg-type]


def test_config_from_env_uses_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "oc_sk_env_key")
    monkeypatch.delenv("OPENCODE_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)

    config = OpenCodeGoConfig.from_env()

    assert config.api_key == "oc_sk_env_key"
    assert config.base_url == "https://opencode.ai/inference/go"
    assert config.chat_model == "deepseek-v4.1-flash"
    assert config.embedding_model == "text-embedding-3-small"


def test_config_from_env_rejects_missing_or_placeholder_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENCODE_API_KEY"):
        OpenCodeGoConfig.from_env()

    monkeypatch.setenv("OPENCODE_API_KEY", "replace-me")
    with pytest.raises(ValueError, match="OPENCODE_API_KEY"):
        OpenCodeGoConfig.from_env()


def test_chat_parses_content_tool_calls_usage_and_sends_stable_session() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200,
            json={
                "model": "deepseek-v4.1-flash",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Xin chào",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "list_files",
                                        "arguments": json.dumps({"filter": "pdf"}),
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "cost": 0.0012,
                },
            },
        )

    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    client = OpenCodeGoClient(make_config(), http_client=http_client, sleep=lambda _: None)
    tools = [
        ToolDefinition(
            name="list_files",
            description="List workspace files",
            parameters={"type": "object", "properties": {}},
        )
    ]

    first = client.chat([ChatMessage(role="user", content="Xin chào")], tools=tools)
    client.chat([ChatMessage(role="user", content="Lần hai")])

    assert isinstance(client, LLMClient)
    assert first.content == "Xin chào"
    assert first.tool_calls[0].id == "call_1"
    assert first.tool_calls[0].name == "list_files"
    assert first.tool_calls[0].arguments == {"filter": "pdf"}
    assert first.usage.prompt_tokens == 10
    assert first.usage.completion_tokens == 5
    assert first.usage.total_tokens == 15
    assert first.usage.cost_usd == pytest.approx(0.0012)
    assert first.finish_reason == "tool_calls"

    assert str(requests[0].url) == "https://example.test/go/openai/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer oc_sk_super_secret"
    assert requests[0].headers["x-opencode-session"].startswith("ses_")
    assert requests[0].headers["x-opencode-session"] == requests[1].headers["x-opencode-session"]
    payload = json.loads(requests[0].content)
    assert payload["model"] == "deepseek-v4.1-flash"
    assert payload["temperature"] == 0.0
    assert payload["tools"][0]["function"]["name"] == "list_files"
    assert "tools" not in json.loads(requests[1].content)


def test_chat_returns_malformed_tool_arguments_as_tool_error_metadata() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "list_files", "arguments": "not json"},
                                }
                            ],
                        }
                    }
                ]
            },
        )

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    response = client.chat([ChatMessage(role="user", content="Xin chào")])

    call = response.tool_calls[0]
    assert call.name == "list_files"
    assert call.arguments == {}
    assert call.arguments_error is not None
    assert "invalid JSON" in call.arguments_error


def test_chat_honours_retry_after_header() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx2.Response(
                429,
                headers={"Retry-After": "2"},
                json={"error": {"message": "rate limited"}},
            )
        return httpx2.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    client = OpenCodeGoClient(
        make_config(backoff_seconds=0.5),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )

    response = client.chat([ChatMessage(role="user", content="hello")])

    assert response.content == "ok"
    assert attempts == 2
    assert sleeps == [2.0]


def test_chat_skips_retries_that_do_not_fit_remaining_timeout() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(
            503,
            headers={"Retry-After": "5"},
            json={"error": {"message": "unavailable"}},
        )

    client = OpenCodeGoClient(
        make_config(backoff_seconds=0.5),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )

    with pytest.raises(LLMProviderError):
        client.chat([ChatMessage(role="user", content="hello")], timeout_seconds=1.0)

    assert attempts == 1
    assert sleeps == []


def test_chat_passes_remaining_timeout_to_request_and_stops_at_zero() -> None:
    captured: list[dict[str, float] | None] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        timeout = request.extensions.get("timeout")
        captured.append(timeout if isinstance(timeout, dict) else None)
        return httpx2.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    client = OpenCodeGoClient(
        make_config(timeout_seconds=60.0),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    client.chat([ChatMessage(role="user", content="hello")], timeout_seconds=3.5)
    assert captured[0] is not None
    assert captured[0]["read"] == pytest.approx(3.5)

    with pytest.raises(LLMProviderError, match="timed out"):
        client.chat([ChatMessage(role="user", content="hello")], timeout_seconds=0.0)


def test_embed_returns_vectors_in_index_order_and_captures_usage() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200,
            json={
                "model": "text-embedding-3-small",
                "data": [
                    {"index": 1, "embedding": [0.3, 0.4]},
                    {"index": 0, "embedding": [0.1, 0.2]},
                ],
                "usage": {"prompt_tokens": 4, "total_tokens": 4, "cost": 0.0001},
            },
        )

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    result = client.embed(["xin chào", "tạm biệt"])

    assert isinstance(client, Embedder)
    assert result.vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert result.usage.prompt_tokens == 4
    assert result.usage.cost_usd == pytest.approx(0.0001)
    assert str(requests[0].url) == "https://example.test/go/openai/v1/embeddings"
    payload = json.loads(requests[0].content)
    assert payload == {"model": "text-embedding-3-small", "input": ["xin chào", "tạm biệt"]}


def test_embed_empty_input_skips_http_call() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("HTTP call must not happen")

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    result = client.embed([])

    assert result.vectors == []


def test_chat_retries_server_errors_with_exponential_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx2.Response(500, json={"error": {"message": "temporary"}})
        return httpx2.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = OpenCodeGoClient(
        make_config(backoff_seconds=0.5),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )

    response = client.chat([ChatMessage(role="user", content="hello")])

    assert response.content == "ok"
    assert attempts == 3
    assert sleeps == [0.5, 1.0]


def test_chat_retries_timeout_and_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx2.ReadTimeout("timed out", request=request)
        return httpx2.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )

    response = client.chat([ChatMessage(role="user", content="hello")])

    assert response.content == "ok"
    assert attempts == 2
    assert sleeps == [0.5]


def test_chat_does_not_retry_client_errors_and_never_leaks_key() -> None:
    attempts = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(400, json={"error": {"message": "bad request"}})

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    with pytest.raises(LLMProviderError) as exc_info:
        client.chat([ChatMessage(role="user", content="hello")])

    assert attempts == 1
    assert "400" in str(exc_info.value)
    assert "oc_sk_super_secret" not in str(exc_info.value)


def test_chat_exhausts_retries_and_raises_provider_error() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(503, json={"error": {"message": "unavailable"}})

    client = OpenCodeGoClient(
        make_config(backoff_seconds=0.25),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=sleeps.append,
    )

    with pytest.raises(LLMProviderError):
        client.chat([ChatMessage(role="user", content="hello")])

    assert attempts == 3
    assert sleeps == [0.25, 0.5]


def test_session_id_override_is_sent() -> None:
    headers: list[httpx2.Headers] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        headers.append(request.headers)
        return httpx2.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=lambda _: None,
    )

    client.chat(
        [ChatMessage(role="user", content="hello")],
        session_id="ses_custom",
    )

    assert headers[0]["x-opencode-session"] == "ses_custom"


def test_sleep_is_not_called_without_retry() -> None:
    sleeps: list[float] = []
    called: Callable[[float], None] = sleeps.append

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    client = OpenCodeGoClient(
        make_config(),
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        sleep=called,
    )

    client.chat([ChatMessage(role="user", content="hello")])

    assert sleeps == []
