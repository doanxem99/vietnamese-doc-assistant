# Issue 93: Run progress, stop, retry and failure recovery

**Goal:** Stream agent status events before each model/tool call, let users stop a run with request abort and generator close, send conversation id first, reject concurrent questions in the same conversation with 409, save short failure messages with one-click retry and keep partial work/provider failure state, bound provider timeouts/retries with Retry-After, return malformed tool arguments as tool errors, report sandbox Docker/image failures, detect streams missing `done`, and redirect to login only on real 401.

**Plan:** Issue #93 (Phase 3 fix task 10, reviewed at `9754239`). No new dependencies/migrations.

**Files:** `core/agent/loop.py`, `core/agent/routing.py`, `core/agent/tools.py`, `core/llm/interfaces.py`, `core/llm/opencode_go.py`, `core/sandbox/runner.py`, `apps/api/routes/workspaces.py`, `apps/web/app/page.tsx`, `apps/web/components/ChatPanel.tsx`, `apps/web/lib/api.ts`, `apps/web/lib/auth-client.ts`, account/admin/login consumers, backend tests, implementation record.

**Verification:** targeted pytest for agent stream/statuses, API SSE/status/409/failure/retry/stop, LLM timeout/Retry-After/malformed args, sandbox unavailable; ruff/format/mypy; web ESLint/tsc/Prettier; browser check for stop/retry/no-done/401 if feasible; CI green; cross-model review before PR.

**Accepted risks:** advisory lock held by request DB connection serializes same-conversation runs only; stopping may let the in-flight provider call finish before generator closes (no further calls made); sandbox unavailable returns a fixed assistant answer; partial provider-failure work remains in traces/run log while failure message is saved.

## Implementation Notes and Verification

- `Agent.stream` generator yields `STATUS_SEARCHING`/`STATUS_SYNTHESIZING` before model calls and `STATUS_CALCULATING`/`STATUS_VERIFYING`/`STATUS_SEARCHING` before tool calls, ending with `AgentRunResult`; `Agent.run` is a wrapper consuming it. Endpoint streams `conversation` first, then `status`, `answer_delta`, `citations`, `artifacts`, `done`.
- Request DB connection holds a session advisory lock (`hashtext('question_run'), hashtext(conversation_id)`) acquired before streaming; second same-conversation question returns 409 `CONVERSATION_BUSY`; lock and connection release in generator/connection close.
- `_stream_events_with_close` wraps sync generator via `iterate_in_threadpool`, closes generator and connection in `finally`; wrapper unit test verifies disconnect stops before next provider step and closes connection; real browser stop aborts request and UI shows `Đã dừng trả lời.`.
- `conversation` event arrives first; frontend stores conversation id from it; failure catches put question back in box, show failure text and a one-click `Gửi lại` button that resends with the same conversation id. Backend failure path saves short assistant failure message and provider-failure engine path finishes run log/traces.
- Provider client accepts optional `timeout_seconds`, enforces deadline across attempts, skips retries that cannot fit, and honors numeric/date `Retry-After`; Agent passes remaining 120s budget to each call. Malformed tool arguments JSON becomes `ToolCall.arguments_error` and Agent returns a tool error message to the model; sandbox exit 125/OSError ends run with `Chức năng tính toán đang gặp sự cố`.
- Frontend detects streams ending without `done` and reports interruption; auth client/page redirect to `/login` only for real 401 (`unauthorized` flag), not network/5xx `/auth/me` failures; browser checks covered status-before-answer, stop abort, failure+retry same conversation, missing done, auth network error (stays `/`), and 401 redirect.
- Backend targeted pytest (new progress/stop/recovery, agent loop, LLM interfaces, streaming, history, phase1 e2e) 58+ passed; ruff/format/mypy pass. Web ESLint/tsc/Prettier/build pass; local production build and mock-server Playwright checks pass. CI and cross-model review pending.
