from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, Field

from core.llm.interfaces import (
    ChatMessage,
    ChatResponse,
    EmbeddingResponse,
    LLMProviderError,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://opencode.ai/inference/go"
DEFAULT_CHAT_MODEL = "deepseek-v4.1-flash"
DEFAULT_CHEAP_MODEL = "hy4-flash"
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
RETRYABLE_STATUS_CODES = {408, 429}


class OpenCodeGoConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_key: str = Field(repr=False)
    base_url: str = DEFAULT_BASE_URL
    chat_model: str = DEFAULT_CHAT_MODEL
    cheap_model: str = DEFAULT_CHEAP_MODEL
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    timeout_seconds: float = 60.0
    max_retries: int = 2
    backoff_seconds: float = 0.5

    @classmethod
    def from_env(cls) -> OpenCodeGoConfig:
        api_key = os.environ.get("OPENCODE_API_KEY", "").strip()
        if not api_key or api_key == "replace-me":
            raise ValueError("OPENCODE_API_KEY is required")
        return cls(
            api_key=api_key,
            base_url=_env_or_default("OPENCODE_BASE_URL", DEFAULT_BASE_URL),
            chat_model=_env_or_default("LLM_MODEL", DEFAULT_CHAT_MODEL),
            cheap_model=_env_or_default("CHEAP_LLM_MODEL", DEFAULT_CHEAP_MODEL),
            embedding_model=_env_or_default("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
        )


def _env_or_default(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


class OpenCodeGoClient:
    def __init__(
        self,
        config: OpenCodeGoConfig,
        *,
        http_client: httpx2.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._client = http_client or httpx2.Client()
        self._sleep = sleep
        self._session_id = f"ses_{uuid.uuid4().hex}"

    @property
    def chat_model(self) -> str:
        return self._config.chat_model

    @property
    def cheap_model(self) -> str:
        return self._config.cheap_model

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
        payload: dict[str, Any] = {
            "model": model or self._config.chat_model,
            "messages": [message.to_openai() for message in messages],
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in tools
            ]

        headers = self._auth_headers()
        headers["x-opencode-session"] = session_id or self._session_id
        data = self._post_json(
            f"{self._base_url}/openai/v1/chat/completions",
            payload,
            headers,
            timeout_seconds=timeout_seconds,
        )
        return self._parse_chat_response(data)

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        if not texts:
            return EmbeddingResponse(vectors=[])

        data = self._post_json(
            f"{self._base_url}/openai/v1/embeddings",
            {"model": self._config.embedding_model, "input": list(texts)},
            self._auth_headers(),
        )
        return self._parse_embedding_response(data, expected_count=len(texts))

    @property
    def _base_url(self) -> str:
        return self._config.base_url.rstrip("/")

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._config.api_key}"}

    def _post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds if timeout_seconds is not None else None
        attempt = 0
        while True:
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LLMProviderError("OpenCode Go request timed out")
                request_timeout = min(self._config.timeout_seconds, remaining)
            else:
                request_timeout = self._config.timeout_seconds
            try:
                response = self._client.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=request_timeout,
                )
            except (httpx2.TimeoutException, httpx2.TransportError) as exc:
                delay = self._retry_delay(attempt)
                if not self._can_retry(attempt, deadline, delay):
                    raise LLMProviderError(
                        f"OpenCode Go request failed: {type(exc).__name__}"
                    ) from exc
                self._sleep_before_retry(delay)
                attempt += 1
                continue

            if response.status_code >= 400:
                if self._is_retryable(response.status_code) and attempt < self._config.max_retries:
                    delay = self._retry_delay(
                        attempt,
                        self._retry_after_seconds(response),
                    )
                    if deadline is not None and time.monotonic() + delay >= deadline:
                        raise LLMProviderError(
                            f"OpenCode Go request failed with HTTP {response.status_code}"
                        )
                    logger.warning(
                        "OpenCode Go request failed with HTTP %s; retrying",
                        response.status_code,
                    )
                    self._sleep_before_retry(delay)
                    attempt += 1
                    continue
                raise LLMProviderError(
                    f"OpenCode Go request failed with HTTP {response.status_code}"
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise LLMProviderError("OpenCode Go returned invalid JSON") from exc
            if not isinstance(data, dict):
                raise LLMProviderError("OpenCode Go returned an unexpected JSON payload")
            return data

    def _retry_delay(self, attempt: int, retry_after: float | None = None) -> float:
        delay = self._config.backoff_seconds * (2.0**attempt)
        if retry_after is not None:
            return max(delay, retry_after)
        return float(delay)

    def _sleep_before_retry(self, delay: float) -> None:
        if delay > 0:
            self._sleep(delay)

    def _can_retry(
        self,
        attempt: int,
        deadline: float | None,
        delay: float,
    ) -> bool:
        if attempt >= self._config.max_retries:
            return False
        return deadline is None or time.monotonic() + delay < deadline

    @staticmethod
    def _retry_after_seconds(response: httpx2.Response) -> float | None:
        raw = response.headers.get("retry-after")
        if raw is None:
            return None
        value = raw.strip()
        try:
            return max(0.0, float(value))
        except ValueError:
            pass
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError):
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return max(0.0, (parsed - datetime.now(UTC)).total_seconds())

    @staticmethod
    def _is_retryable(status_code: int) -> bool:
        return status_code >= 500 or status_code in RETRYABLE_STATUS_CODES

    def _parse_chat_response(self, data: dict[str, Any]) -> ChatResponse:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMProviderError("OpenCode Go chat response has no choices")
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            raise LLMProviderError("OpenCode Go chat response has an invalid choice")
        message = first_choice.get("message")
        if not isinstance(message, dict):
            raise LLMProviderError("OpenCode Go chat response has no message")

        raw_content = message.get("content")
        content = raw_content if isinstance(raw_content, str) else ""
        tool_calls = self._parse_tool_calls(message.get("tool_calls"))
        finish_reason = first_choice.get("finish_reason")
        model = data.get("model")
        return ChatResponse(
            content=content,
            tool_calls=tool_calls,
            usage=_parse_usage(data.get("usage")),
            model=model if isinstance(model, str) else None,
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        )

    @staticmethod
    def _parse_tool_calls(raw_tool_calls: Any) -> list[ToolCall]:
        if raw_tool_calls is None:
            return []
        if not isinstance(raw_tool_calls, list):
            raise LLMProviderError("OpenCode Go returned invalid tool calls")

        tool_calls: list[ToolCall] = []
        for raw_tool_call in raw_tool_calls:
            if not isinstance(raw_tool_call, dict):
                raise LLMProviderError("OpenCode Go returned invalid tool call")
            function = raw_tool_call.get("function")
            if not isinstance(function, dict):
                raise LLMProviderError("OpenCode Go returned invalid tool call")
            name = function.get("name")
            raw_arguments = function.get("arguments", "{}")
            if not isinstance(name, str):
                raise LLMProviderError("OpenCode Go returned invalid tool call")
            arguments: dict[str, Any] = {}
            arguments_error: str | None = None
            if not isinstance(raw_arguments, str):
                arguments_error = "arguments must be a JSON string"
            else:
                try:
                    parsed = json.loads(raw_arguments)
                except json.JSONDecodeError:
                    arguments_error = "invalid JSON"
                else:
                    if isinstance(parsed, dict):
                        arguments = parsed
                    else:
                        arguments_error = "arguments must be a JSON object"
            tool_calls.append(
                ToolCall(
                    id=str(raw_tool_call.get("id", "")),
                    name=name,
                    arguments=arguments,
                    arguments_error=arguments_error,
                )
            )
        return tool_calls

    @staticmethod
    def _parse_embedding_response(
        data: dict[str, Any],
        *,
        expected_count: int,
    ) -> EmbeddingResponse:
        raw_items = data.get("data")
        if not isinstance(raw_items, list):
            raise LLMProviderError("OpenCode Go embedding response has no data")

        indexed: list[tuple[int, list[float]]] = []
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                raise LLMProviderError("OpenCode Go embedding response has invalid data")
            index = raw_item.get("index")
            embedding = raw_item.get("embedding")
            if (
                not isinstance(index, int)
                or not isinstance(embedding, list)
                or not all(isinstance(value, (int, float)) for value in embedding)
            ):
                raise LLMProviderError("OpenCode Go embedding response has invalid data")
            indexed.append((index, [float(value) for value in embedding]))

        if len(indexed) != expected_count:
            raise LLMProviderError("OpenCode Go returned an unexpected number of embeddings")
        indexed.sort(key=lambda item: item[0])
        model = data.get("model")
        return EmbeddingResponse(
            vectors=[vector for _, vector in indexed],
            usage=_parse_usage(data.get("usage")),
            model=model if isinstance(model, str) else None,
        )


def _parse_usage(raw_usage: Any) -> TokenUsage:
    if not isinstance(raw_usage, dict):
        return TokenUsage()
    prompt_tokens = _parse_int(raw_usage.get("prompt_tokens"))
    completion_tokens = _parse_int(raw_usage.get("completion_tokens"))
    total_tokens = _parse_int(raw_usage.get("total_tokens"))
    cost = raw_usage.get("cost")
    cost_usd = float(cost) if isinstance(cost, (int, float)) else None
    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cost_usd=cost_usd,
    )


def _parse_int(value: Any) -> int:
    return value if isinstance(value, int) else 0
