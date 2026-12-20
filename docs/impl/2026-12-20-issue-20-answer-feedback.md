# Issue 20: Answer Feedback Buttons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Persist per-answer thumbs up/down feedback with an optional note, scoped to the workspace, and expose compact feedback controls with a saved confirmation in the UI.

**Architecture:** Add a migration linking the existing `feedback` table to `run_logs.run_id` (the answer run id already emitted in the SSE `done` event). Add one workspace-scoped FastAPI endpoint with upsert semantics. Render a small client component under each completed assistant answer that posts rating and note and reports success/error inline.

**Tech Stack:** Python 3.12, FastAPI, PostgreSQL, pytest, Next.js 16, TypeScript, Tailwind CSS 4.

**Spec:** GitHub issue #20 and `PROJECT_BRIEF.md`; UI guidance from `PRODUCT.md`, `DESIGN.md`, and `impeccable` Operate mode.

**Plan path:** this document (approved by owner on 2026-12-20, native inline execution).

## Global Constraints

- Feedback belongs to one workspace and one answer run; cross-workspace writes return 404.
- Rating is exactly `1` or `-1`; note is optional, trimmed, max 2000 characters.
- One feedback row per answer run; resubmitting updates rating/note.
- No emoji/icon clutter; Vietnamese controls; compact layout.
- UI quality gate: impeccable audit score >= 90/100, no P0/P1, verified at 375px, 768px, 1280px, 1440px.

## Review Focus

- Cross-workspace run id cannot be rated or update another row.
- Invalid rating, blank note, oversized note, and repeated submit behave predictably.
- Feedback survives reload at DB level and only one row exists per run.
- Feedback controls do not shift or overflow narrow answer cards at 375px.
- Stream errors before `done` have no run id, so feedback controls stay hidden.

### Task 1: Feedback schema and persistence endpoint

**Files:**
- Create: `apps/api/migrations/004_feedback.sql`
- Modify: `core/models.py` (`FeedbackRecord`)
- Modify: `core/repository.py` (`get_run_log`, `upsert_feedback`)
- Modify: `apps/api/routes/workspaces.py` (`FeedbackRequest`, POST route)
- Create: `tests/test_feedback_api.py`

**Interfaces:**
- `POST /workspaces/{workspace_id}/runs/{run_id}/feedback` body `{rating: 1 | -1, note?: string | null}` -> `FeedbackRecord` (HTTP 200).
- 404 if workspace, run, or workspace-owned run is missing; 422 for invalid rating or note > 2000 chars.
- `upsert_feedback(conn, *, workspace_id, run_id, rating, note) -> FeedbackRecord` performs insert/update on unique `run_id`.

- [x] **Step 1: Write failing API tests** for persistence, upsert, validation, optional/blank note, and cross-workspace 404.
- [x] **Step 2: Run tests and watch fail.**
- [x] **Step 3: Add migration and repository/model/route implementation.**
- [x] **Step 4: Run tests green and verify DB row count stays 1 after resubmit.**

### Task 2: Compact feedback controls in answer UI

**Files:**
- Create: `apps/web/components/AnswerFeedback.tsx`
- Modify: `apps/web/components/ChatPanel.tsx` (`ChatMessage.runId`, `onFeedback`)
- Modify: `apps/web/app/page.tsx` (`handleFeedback`, pass `runId` from done payload)
- Modify: `apps/web/lib/api.ts` (`FeedbackRecord`, `submitFeedback`)

**Interfaces:**
- `submitFeedback(workspaceId, runId, rating: 1 | -1, note: string): Promise<FeedbackRecord>`.
- `AnswerFeedback` props: `{ runId: string; onFeedback: (runId: string, rating: 1 | -1, note: string) => Promise<void> }`.
- Controls: text buttons `Hữu ích` / `Chưa hữu ích` (`aria-pressed`), single-line optional note input, `Gửi phản hồi` button, status `Đã lưu phản hồi.`, error alert.

- [x] **Step 1: Add API client and message runId wiring.**
- [x] **Step 2: Implement `AnswerFeedback` and render under completed assistant messages with `runId`.**
- [x] **Step 3: Run web lint/typecheck/format/build.**
- [x] **Step 4: Verify rendered UI with a scripted local answer server at 375/768/1280/1440; run impeccable detect and audit >=90/100.**

## Verification

- `.venv/bin/python -m ruff check .`
- `.venv/bin/python -m ruff format --check .`
- `.venv/bin/python -m mypy apps core evals tests`
- `.venv/bin/python -m pytest -q`
- `.venv/bin/python -m evals.run --provider fake --limit 10 --runs 1 --output-dir /tmp/eval-smoke`
- web: `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build`
- `docker compose config --quiet`

## Verification Results

- Backend: `ruff check .`, `ruff format --check .`, `mypy apps core evals tests`, `pytest -q` -> 148 passed, 1 skipped.
- Web: `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build` -> PASS.
- Compose: `docker compose config --quiet` -> PASS.
- Browser interaction against a scripted local answer server: asked a question, selected `Hữu ích`, entered note, clicked `Gửi phản hồi`, saw `Đã lưu phản hồi.`, and verified DB row rating 1 with matching note.
- Responsive screenshots at 375px, 768px, 1280px, 1440px: no horizontal overflow; controls stay inside answer card; input/button stack cleanly on narrow widths.
- Impeccable detector on changed UI files -> `[]` no findings.
- Impeccable self-audit: Accessibility 4/4, Performance 4/4, Theming 4/4, Responsive Design 4/4, Implementation Integrity 4/4 -> **20/20 (100/100)**, no P0/P1. Contrast pairs checked: danger 8.16:1, accent-soft 5.71:1, muted 6.72:1, on-accent 6.8:1.

## Accepted Risks and Shortcuts

- `shortcut: feedback is keyed by run_id, not persisted conversation message_id (phase 3 adds conversation history); existing message_id column stays unused for now.`
- `shortcut: UI shows a local saved confirmation only; it does not reload previous feedback after page refresh because conversation history is a phase 3 feature.`

## Completion Criteria

- Every answer can be rated and optionally annotated.
- Feedback cannot cross workspace boundaries.
- Backend tests cover persistence, validation, access control, and upsert.
- UI stays compact, passes impeccable detector/audit gate, responsive at four widths.
- All CI checks pass, PR merged only after green CI.
