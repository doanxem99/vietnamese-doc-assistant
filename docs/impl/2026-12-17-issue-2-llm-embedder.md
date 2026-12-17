# Issue 2: LLMClient and Embedder interfaces with OpenCode Go provider

## Goal

Add typed, swappable chat and embedding interfaces with an OpenCode Go OpenAI-compatible implementation, retries, timeout handling, usage capture, and mocked tests.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #2.

## Files

| Path | Responsibility |
|---|---|
| `core/llm/interfaces.py` | Public chat and embedding models plus `LLMClient` and `Embedder` protocols |
| `core/llm/opencode_go.py` | OpenCode Go configuration and OpenAI-compatible HTTP provider |
| `core/llm/__init__.py` | Re-export the public interfaces and provider |
| `tests/test_llm_interfaces.py` | Interface and provider unit tests with mocked HTTP |
| `tests/test_live_opencode.py` | Opt-in live smoke test for OpenCode Go |
| `pyproject.toml` | Move `httpx2` to runtime dependencies |

## Interfaces

- `LLMClient.chat(messages, tools=None, *, temperature=0.0, session_id=None) -> ChatResponse`
- `Embedder.embed(texts) -> EmbeddingResponse`
- `OpenCodeGoConfig.from_env()` reads `OPENCODE_API_KEY`, `OPENCODE_BASE_URL`, `LLM_MODEL`, `EMBEDDING_MODEL`.
- `OpenCodeGoClient(config, http_client=None, sleep=time.sleep)` implements both protocols.
- Defaults: base URL `https://opencode.ai/inference/go`, chat model `deepseek-v4.1-flash`, embedding model `text-embedding-3-small`.
- Chat endpoint: `<base>/openai/v1/chat/completions`; embedding endpoint: `<base>/openai/v1/embeddings`.
- Chat sends `x-opencode-session` with a stable session id generated once per client unless overridden.
- Timeout and connection/HTTP 429/5xx errors retry 2 times with exponential backoff.

## Tasks

1. [x] Write failing tests for config/env loading, chat parsing, tool-call parsing, stable session header, embedding parsing, retries/backoff, timeout, and exhausted errors.
2. [x] Implement the typed interfaces and provider until the unit tests pass.
3. [x] Add the opt-in live smoke test and verify against the real OpenCode Go endpoint.
4. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 13 passed, 1 skipped (live smoke skipped by default).
- `.venv/bin/python -m ruff check .` and `ruff format --check .`: pass.
- `.venv/bin/python -m mypy apps core tests`: pass.
- Live smoke test with `RUN_LIVE_LLM_TESTS=1` and local `.env`: 1 passed. It exercised `deepseek-v4.1-flash` chat and `text-embedding-3-small` embeddings.
- API key is hidden from config repr, request errors, and logs.

## Accepted risks and shortcuts

- Synchronous HTTP client only; async streaming can wrap it later if needed.
- Tool-call arguments must be valid JSON objects; invalid JSON raises a provider error.
- No automatic token pricing table; cost is captured only when the provider returns it.
