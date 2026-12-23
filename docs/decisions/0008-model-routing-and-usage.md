# 0008: Deterministic model routing and per-answer usage display

## Decision

Classify each Vietnamese question before the agent loop with a small deterministic score: hard keywords (+2 each), math symbols (+2), question length over 18 tokens (+1), multiple question marks (+1). Scores >= 2 use the strong `LLM_MODEL` (default `deepseek-v4.1-flash`); lower scores use `CHEAP_LLM_MODEL` (default `hy4-flash`, an OpenCode Go model). Store the full `RoutingDecision` and selected model on `run_logs` (`routing_decision` JSONB, `model` text) alongside existing token/cost/seconds totals. Return usage and routing on SSE `done`, join run-log usage into conversation history, and display a compact line under each completed answer.

## Why

- Deterministic classification is testable, fast, free, and avoids an extra model call just to decide routing.
- Simple outline/lookup questions can use a cheaper model without risking complex calculations, which keep the stronger model.
- Persisting decisions and usage on the existing run log keeps one source of truth for live SSE answers, reloaded history, and future admin/evaluation views.
- Joining usage into conversation messages avoids duplicating token/cost fields in the messages table.

## Consequences

- Heuristics are intentionally conservative; keywords such as `chiết khấu` or `doanh thu` route to the strong model even when the question is a document lookup.
- Real provider cost remains provider-reported (`cost_usd` may be `0.0` or null under subscription/usage responses); the UI labels missing cost as `chi phí không rõ`.
- Routing accuracy is verified on the dev split against Phase 2 targets; the held-back test split remains protected from tuning.
