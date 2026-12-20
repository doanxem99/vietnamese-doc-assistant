# Issue 21: Token Reduction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Lower average tokens per question by shortening prompts, tightening safe truncation limits, and caching workspace file summaries, while preserving all answer rules and tool contracts.

**Architecture:** Rewrite `SYSTEM_PROMPT` more densely with the same citation/artifact/refusal/workflow rules. Lower the passage, stdout, and dataframe-row limits and share constants with API citation truncation. Cache formatted workspace summaries keyed by workspace id plus a file-state fingerprint (file count, latest `files.updated_at`, max chunk page). Record before/after dev-split token measurements from owner-approved real runs.

**Tech Stack:** Python 3.12, pytest, psycopg, FastAPI, existing agent loop.

**Spec:** GitHub issue #21 and `PROJECT_BRIEF.md`.

**Plan path:** this document (approved by owner).

## Global Constraints

- Do not remove or weaken any answer rule, citation rule, artifact rule, refusal rule, or tool contract.
- Tune on dev split only; ask owner before every real-model run (`--provider opencode`).
- Do not rerun the held-back test split without owner decision.
- Cache must be workspace-isolated and invalidate when file count, file metadata/profile, or page count changes.
- Existing tests must keep passing or be updated to use the shared truncation constants.

## Review Focus

- A stale cached summary after upload, profile update, cleaning confirmation, or chunk/page change.
- Cross-workspace cache key collision.
- Prompt shortening drops a required rule or exact refusal phrase.
- Truncating passages/stdout/dataframe rows breaks verifier numbers or citation display.
- Cache growth across many workspaces/requests stays bounded.

### Task 1: Compact system prompt without rule loss

**Files:**
- Modify: `core/agent/prompts.py`
- Test: `tests/test_prompts.py`

**Interfaces:**
- `SYSTEM_PROMPT` stays a string; keeps exact refusal phrase, tool names, 12-call budget, one-chunk citation rule, workflow recipe.

- [x] **Step 1: Write failing prompt compactness/rule test** asserting required rule phrases and `len(SYSTEM_PROMPT) <= 1400`.
- [x] **Step 2: Run test and watch fail.**
- [x] **Step 3: Rewrite prompt densely in Vietnamese, preserving rules and exact test-required phrases.**
- [x] **Step 4: Run test green and verify existing prompt assertions.**

### Task 2: Tighter safe truncation limits

**Files:**
- Modify: `core/retrieval/hybrid.py` (`MAX_PASSAGE_CHARS = 1000`)
- Modify: `core/sandbox/runner.py` (`MAX_STDOUT_CHARS = 1200`)
- Modify: `core/retrieval/tools.py` (`MAX_DATAFRAME_ROWS = 10`)
- Modify: `apps/api/routes/workspaces.py` (use `MAX_PASSAGE_CHARS` for citation text slice)
- Test: `tests/test_hybrid_retrieval.py`, `tests/test_retrieval_tools.py`, `tests/test_sandbox.py`

**Interfaces:**
- Shared constants `MAX_PASSAGE_CHARS`, `MAX_STDOUT_CHARS`, `MAX_DATAFRAME_ROWS`; tests assert lengths against constants and bounded limits.

- [x] **Step 1: Update tests to use constants and assert bounded values (1000, 1200, 10); watch fail.**
- [x] **Step 2: Update constants and API citation slice.**
- [x] **Step 3: Run retrieval, sandbox, streaming tests green.**

### Task 3: Cache workspace summaries

**Files:**
- Modify: `core/agent/prompts.py`
- Test: `tests/test_prompts.py`

**Interfaces:**
- `build_workspace_summary(conn, workspace_id) -> str | None` uses bounded module cache keyed by workspace id + fingerprint (file count, latest updated_at, max page count).
- `clear_workspace_summary_cache() -> None` for tests/operations.

- [x] **Step 1: Write failing cache test** counting `list_file_info` calls: second call hits cache; profile/status update changes fingerprint and recomputes; second workspace isolated; cache bounded.
- [x] **Step 2: Run test and watch fail.**
- [x] **Step 3: Implement cache + invalidation fingerprint.**
- [x] **Step 4: Run test green and full prompt/agent tests.**

### Task 4: Measure before/after on dev split and record

**Files:**
- Modify: `docs/results.md` (append token-reduction section) and `docs/impl/2026-12-20-issue-21-token-reduction.md` (verification notes).

**Baseline:** dev split at commit `20dc06b`: 16,358.9 tokens/question, accuracy 98.5%, citation correctness 100.0%, refusal 100.0%, stability 95.6%, median latency 15.02s.

- [x] **Step 1: Ask owner approval and run dev split on new main commit:** `python -m evals.run --provider opencode --split dev --runs 3`.
- [x] **Step 2: Check accuracy/citation/stability/latency targets; fix regressions on dev and rerun with owner approval if needed.**
- [x] **Step 3: Record before/after tokens, accuracy, date, and commit on `main` in `docs/results.md`.**
- [x] **Step 4: Do not rerun test split without owner decision; note that decision in results.**

## Verification

- `.venv/bin/python -m ruff check .`
- `.venv/bin/python -m ruff format --check .`
- `.venv/bin/python -m mypy apps core evals tests`
- `.venv/bin/python -m pytest -q`
- `.venv/bin/python -m evals.run --provider fake --limit 10 --runs 1 --output-dir /tmp/eval-smoke`
- `docker compose config --quiet`

## Implementation Notes and Verification (Tasks 1-3)

- `SYSTEM_PROMPT` shortened from 1917 to 1396 characters while keeping citation, artifact, refusal, prompt-injection, one-chunk, workflow, and 12-call rules. Refusal rule now forbids extra words or punctuation, and the workflow says to refuse after 2 fruitless searches.
- Truncation limits: `MAX_PASSAGE_CHARS = 1000`, `MAX_STDOUT_CHARS = 1200`, `MAX_DATAFRAME_ROWS = 10`; API citation text uses `MAX_PASSAGE_CHARS`.
- Workspace summary cache: bounded at 64 entries, keyed by `(workspace_id, fingerprint)`; fingerprint includes file count, latest `files.updated_at`, and max chunk page; `clear_workspace_summary_cache()` exposed for tests.
- `tests/test_prompts.py` covers prompt compactness/rules and cache hits, workspace isolation, and profile invalidation.
- Local checks (Tasks 1-3): ruff check/format pass; mypy pass; pytest **150 passed, 1 skipped**; fake-provider smoke eval answers 100%; web lint/typecheck/format/build pass; compose config pass.
- First real dev measurement on `3d012c5`: 18,942.8 tokens/question, accuracy 96.3%, citation 98.7%, refusal 91.7%, stability 88.9%, latency 14.95s. Unanswerable questions looped through up to 10 tool calls and two answers added trailing punctuation.

## Follow-up Fix After First Dev Measurement

- Added `MAX_SEARCH_CALLS = 2` in `core/agent/loop.py`; once reached, `search_documents` is removed from the next LLM tool list and any extra search call returns `SEARCH_LIMIT_NOTE` without executing. `run_python` stays available for mixed questions.
- Added tests for the search cap and mixed-question `run_python` availability; full local suite **152 passed, 1 skipped**; ruff, format, mypy, fake smoke eval, compose config pass.
- Task 4 real dev measurement completed on `main` at `79383cc` (2026-12-20): **14,826.7 tokens/question** (65.1% lower than phase 1 baseline 42,446.9; 9.4% lower than dev baseline 16,358.9), accuracy 99.3%, citation 98.7%, refusal 100.0%, stability 97.8%, median latency 11.42s. The held-back test split was not rerun.
- Full local checks after the follow-up: ruff check/format pass; mypy pass; pytest **152 passed, 1 skipped**; fake smoke eval pass; compose config pass.

## Accepted Risks and Shortcuts

- `shortcut: workspace summary cache is per process (API/eval worker each have one); cross-process changes are detected by fingerprint query, so stale entries only persist if file count, latest updated_at, and max page are unchanged.`
- `shortcut: cache max 64 workspace entries with simple clear-oldest eviction; fine for current single-tenant local workload.`
- `shortcut: token measurement uses dev split because test split is held back; test split not rerun for this issue without owner decision.`
- `shortcut: search_documents capped at 2 per run; if a genuine answer needs more searches, raise MAX_SEARCH_CALLS.`

## Completion Criteria

- Prompt shorter with all answer rules/tool contracts intact.
- Truncation limits tightened and tested.
- File summaries cached with correct invalidation and bounded size.
- Before/after real dev token numbers recorded with commit and date.
- All CI checks pass, PR merged only after green CI.
