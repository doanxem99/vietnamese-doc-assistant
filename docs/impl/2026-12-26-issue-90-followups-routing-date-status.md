# Issue 90: Follow-up questions, routing, Vietnam date and file status

**Goal:** Send recent answered conversation turns to the model as context only, route from previous and current question, tell the model Vietnam's today date and allow its numbers in the checker, expose file status through `list_files`/workspace summary and name not-ready files under refusals.

**Plan:** Issue #90 (Phase 3 fix task 7, reviewed at `9754239`). Owner evaluation request deferred until implementation/PR checks; no paid model calls without approval.

**Files:** `core/repository.py`, `core/agent/loop.py`, `core/agent/routing.py`, `core/agent/prompts.py`, `core/agent/verifier.py`, `core/agent/self_check.py`, `core/retrieval/tools.py`, `apps/api/routes/workspaces.py`, `apps/web/components/ChatPanel.tsx`, tests, implementation record.

**Verification:** targeted pytest for follow-up history/routing/verifier/prompts/retrieval/workspace API; ruff/format/mypy; web lint/tsc/prettier; CI green; cross-model review before PR.

**Accepted risks:** history is limited to last 6 answered messages (1,000 chars each) and never counts as evidence; refusal note is appended to saved answer text and run log final answer stays the bare model answer.

## Implementation Notes and Verification

- Added `list_recent_messages` and `build_history_messages` (last 6 raw messages, skips unanswered questions/dangling roles, cuts each content to 1,000 chars); `/questions` loads before saving new question and passes history between system and current question for existing conversations only.
- `route_question`/`route_llm` accept `previous_question`, match keyword phrases with word boundaries, add `nhiều nhất`/`ít nhất`/`biểu đồ`/`xếp hạng`, and only treat arithmetic slash (not digit/digit) as `math_symbol`.
- `system_prompt_with_workspace` adds Vietnam date (`UTC+7`) plus history-only explanation rule; verifier/self-check accept `today` and allow its `DD/MM/YYYY` numbers as evidence; Agent uses one resolved date for both prompt and checker.
- `FileInfo` includes file status in `list_files`; workspace summary shows `[trạng thái: ...]`; refusal answers append `Tệp chưa sẵn sàng: name (status).` for non-ready files, and refusal UI preserves line breaks.
- Targeted pytest (routing minus localhost-hardcoded API test, verifier, prompts, agent loop, history API, workspace API) 76 passed; ruff/format/mypy pass; ESLint/tsc/prettier pass. CI and cross-model review pending.
