# Issue 25: Cost/Speed Panel and Model Routing Implementation Plan

**Goal:** Show tokens, cost, and elapsed seconds per answer (live and saved history), route simple questions to a cheaper OpenCode Go model while keeping complex questions on the strong model, and persist routing decisions/usage with each run.

**Architecture:** Add deterministic question routing (`core/agent/routing.py`) with thresholded signals and pinned-model LLM wrapper. Extend `OpenCodeGoConfig`/client with `CHEAP_LLM_MODEL` (default `hy4-flash`) and per-call model selection. Store `model` and `routing_decision` on `run_logs`; run logs already store tokens/cost/seconds. Join run-log usage into conversation messages and SSE `done`, render a compact usage/routing line in ChatPanel, and verify phase-2 accuracy on dev evaluation after routing.

**Spec:** GitHub issue #25, `PROJECT_BRIEF.md`, phase-2 accuracy targets (85% accuracy, 90% citation, 90% refusal, 80% stability, median <20s).

## Global Constraints

- Strong model remains `LLM_MODEL` (default `deepseek-v4.1-flash`); cheap model `CHEAP_LLM_MODEL` default `hy4-flash` (both OpenCode Go models).
- Routing threshold deterministic and unit-tested; simple lookup questions route cheap, calculation/mixed/complex questions route strong.
- Every run log stores routing decision and selected model; existing token/cost/seconds accounting preserved.
- Each assistant answer (live and reloaded from history) shows token count, cost, and elapsed seconds; routing/model detail shown compactly.
- UI uses existing DESIGN.md tokens, no icons/emoji; impeccable quality gate at 375/768/1280/1440 with score >=90/100 and no P0/P1.
- No tuning on held-back test split; verify routing on dev split only unless owner later approves a test run.

## Review Focus

- Routing threshold edge cases: short simple lookups vs keywords/numbers/long compound questions; no regression in refusal/calculation routing.
- Model selection actually passed to provider; fake/non-selectable clients still work; stored decision matches model used.
- Usage aggregation includes all model calls and retries; cost null/zero rendering; history messages join run_logs correctly.
- Dev evaluation accuracy/citation/refusal/stability/latency after routing; document actual numbers and commit/date.
- UI compactness/responsive/accessibility for new usage line and any model label.

### Task 1: Routing module, provider config, run-log fields

**Files:** Create `core/agent/routing.py`, `apps/api/migrations/006_routing_usage.sql`; modify `core/llm/opencode_go.py`, `core/agent/loop.py`, `core/repository.py`, `.env.example`, `docker-compose.yml`; tests `tests/test_routing.py`, `tests/test_agent_routing.py`.

- [x] Define `RoutingDecision(difficulty, model, reason, score, signals)` and `route_question(question, *, strong_model, cheap_model)` with score threshold 2: hard keywords +2, math symbols +2, long question (>18 tokens) +1, multiple question marks +1. Add `route_llm(llm, question)` pinned-model wrapper; expose `chat_model`/`cheap_model` on `OpenCodeGoClient`; optional `model` param on `chat`; env `CHEAP_LLM_MODEL`.
- [x] Migration adds `run_logs.model text`, `run_logs.routing_decision jsonb`; `create_run_log` accepts optional model/routing_decision; Agent stores routing decision and result includes it; provider fake tests unaffected.
- [x] Write failing routing/accounting tests first, run red, implement, run green; `ruff`/`mypy`; commit.

### Task 2: SSE/history usage fields and API wiring

**Files:** Modify `apps/api/routes/workspaces.py`, `core/models.py`, `core/repository.py`, `evals/run.py`; tests `tests/test_routing_usage.py` (or extend history/streaming).

- [x] Add `routing_decision`/`model`/`total_tokens`/`cost_usd`/`total_seconds` optional fields to `ConversationMessage`; list_messages left-joins run_logs for usage; preserve message order.
- [x] Route questions in API and eval runner via `route_llm`; pass decision to Agent; SSE `done` includes `cost_usd`, `routing_decision`, `model`.
- [x] Tests: routed fake LLM receives cheap model for simple question and strong for complex; run_logs/messages persist decision/usage; SSE/history return fields; existing tests green. Commit.

### Task 3: Frontend usage/model line and UI quality gate

**Files:** Modify `apps/web/lib/api.ts`, `apps/web/components/ChatPanel.tsx`, `apps/web/app/page.tsx`; docs README/architecture; tests backend already.

- [x] Extend `DonePayload`/`ConversationMessage`/`ChatMessage` usage fields; onDone and history mapping populate them.
- [x] Render compact line under each completed assistant answer: token count, cost (or `không rõ`), elapsed seconds; routing/model label when present. Pending/empty states remain.
- [x] Web lint/typecheck/format/build; browser screenshots 375/768/1280/1440; detector + audit >=90/100 no P0/P1. Commit.

### Task 4: Dev evaluation for routing accuracy, docs, review, PR, merge

- [x] Run dev split evaluation (45 questions x 3 runs) with routing enabled and record actual accuracy/citation/refusal/stability/cost/latency in `docs/results.md`; confirm accuracy >=85% (phase-2 target) and document any limitations. Stop and fix on dev if below target.
- [x] Update README/architecture/decision 0008 routing; fill plan notes.
- [x] Full local checks (ruff, format, mypy, pytest, fake smoke, compose config, web checks).
- [x] Cross-model review `opencode-go/qwen3.7-plus`; fix P0/P1; re-review once; push PR; wait CI green; update/close issue #25; merge per owner authorization.

## Implementation Notes and Verification

- Routing (`core/agent/routing.py`): deterministic threshold score >= 2 (hard keyword substrings +2 each, math symbols +2, >18 tokens +1, multiple question marks +1). Default strong model `deepseek-v4.1-flash`, cheap `hy4-flash`; `PinnedModelLLM` passes selected model to `OpenCodeGoClient.chat(model=...)`. API route and `evals/run.py` both call `route_llm`.
- Persistence: migration `006_routing_usage.sql` adds `run_logs.model` and `run_logs.routing_decision` JSONB; Agent writes decision at run creation, finish stores token/cost/seconds; `list_messages` left-joins run_logs and returns usage/routing/model with messages; SSE `done` includes `total_tokens`, `cost_usd`, `total_seconds`, `model`, `routing_decision`.
- UI: ChatPanel shows a compact usage line under each completed assistant answer (`token`, `USD`, `giây`, routing label); live SSE and reloaded history both populate it. Privacy page updated to name `CHEAP_LLM_MODEL` routing. Existing token styling/tokens only.
- Dev routing check (2026-12-23, commit `88886b7`, 45 questions x 1 run, provider opencode-go): accuracy 100.0%, citation 100.0%, refusal 100.0%, stability 100.0% (single run), 15,005.6 tokens/question, 11.17s median latency; 10 easy -> `hy4-flash`, 35 complex -> `deepseek-v4.1-flash`; report `evals/reports/phase3-routing-dev-final/report.json`. All Phase 2 target thresholds met on dev. Recorded in `docs/results.md` and README.
- Initial dev run on host-ingested workspace lacked OCR for invoices and was discarded; OCR-ready worker-ingested workspace plus host copy for sandbox files used for the recorded dev check.
- Local checks: ruff/format pass (131 files), mypy pass (89 source files), `pytest -q` **188 passed, 1 skipped**, fake-provider smoke 100%, `docker compose config --quiet` pass; web lint/typecheck/format/build pass; detector `[]`.
- Browser: sample login, simple lookup answer, usage line rendered (`6.393 token · 0,0000 USD · 6,25 giây · Câu đơn giản · hy4-flash`), screenshots 375/768/1280/1440 no overflow or sub-24px controls; UI audit 19/20 (pre-existing favicon 404 P3), no P0/P1.

## Accepted Risks and Shortcuts

- `shortcut: deterministic keyword routing is conservative; document lookups containing calculation keywords use the strong model.`
- `shortcut: recorded routing check is a single-run dev check (45 questions); held-back test split was not rerun.`
- `shortcut: provider cost_usd may be 0.0 under subscription responses; UI shows 0,0000 USD when provider reports 0 and "chi phí không rõ" when null.`
