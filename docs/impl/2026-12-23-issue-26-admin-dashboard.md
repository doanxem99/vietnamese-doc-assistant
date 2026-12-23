# Issue 26: Admin Evaluation Dashboard Implementation Plan

**Goal:** Add an admin-only API and page showing per-evaluation-run accuracy, citation correctness, refusal accuracy, stability, cost, latency, date, and commit, with aggregate summary and empty states.

**Architecture:** Load `report.json` files from a configurable `EVAL_REPORTS_DIR` (default repository `evals/reports`) in `core/evaluation_reports.py`, validate into summaries, aggregate averages, and expose `GET /admin/evaluation-runs` protected by `get_current_user` plus `is_admin`. Add `/admin` Next.js page gated by current user; admin nav link appears only for admin users. Mount reports directory read-only into API Compose service; document promoting admin users.

**Spec:** GitHub issue #26, `PROJECT_BRIEF.md` (admin evaluation dashboard).

## Global Constraints

- Unauthenticated API 401; non-admin API 403; admin API 200. UI redirects unauthenticated to `/login`, shows clear access denied for non-admin.
- Ignore missing reports directory and malformed report files gracefully; empty state explains how reports are generated.
- Reports sorted newest first by `generated_at`; averages computed over valid reports; per-run date/commit shown.
- No evaluation code/prompt changes; no held-back test rerun.
- UI uses existing DESIGN.md tokens, no icons/emoji, compact responsive table/list at 375/768/1280/1440; impeccable quality gate >=90/100, no P0/P1.
- Document how to set `is_admin` for a user (SQL) and `EVAL_REPORTS_DIR`.

## Review Focus

- Authorization bypass: admin endpoint must not leak report metadata to non-admin or unauthenticated users.
- Report parsing/aggregation: malformed JSON, missing metrics, missing directory, multiple reports, sorting/date parsing.
- Consistent format for `evals.reports` schemas (existing phase 1/2 report JSON).
- UI empty/loading/error states, mobile overflow, non-admin access messaging.

### Task 1: Report loader, aggregation, and settings

**Files:** Create `core/evaluation_reports.py`; modify `apps/api/config.py`, `.env.example`; tests `tests/test_evaluation_reports.py`.

**Interfaces:**
- `EvaluationRunSummary(run_id, generated_at, commit, provider, split, questions, runs_per_question, accuracy, citation_correctness, refusal_accuracy, stability, average_tokens_per_question, median_latency_seconds, total_tokens, total_cost_usd)`
- `EvaluationAverages(accuracy, citation_correctness, refusal_accuracy, stability, average_tokens_per_question, median_latency_seconds, run_count)`
- `load_evaluation_runs(directory: Path) -> list[EvaluationRunSummary]`
- `summarize_evaluation_runs(runs) -> EvaluationAverages | None`
- `Settings.eval_reports_dir: Path`, env `EVAL_REPORTS_DIR`, default repo `evals/reports`.

- [x] Write failing tests for parsing multiple reports, sort order, malformed/missing skipped, missing directory empty, averages; implement; run green; commit.

### Task 2: Admin API route and authorization

**Files:** Create `apps/api/routes/admin.py`; modify `apps/api/main.py`, `docker-compose.yml`; tests `tests/test_admin_dashboard.py`.

**Interfaces:** `GET /admin/evaluation-runs` -> `EvaluationDashboard(run_count, runs, averages)`; admin check returns 403 `"Bạn không có quyền truy cập trang quản trị."` for non-admin; 401 unauth; empty reports 200 empty list/averages null.

- [x] Write failing API tests (admin aggregation/order, non-admin 403, unauth 401, empty/missing dir 200); implement router + include + compose reports mount; run green; commit.

### Task 3: Admin page and navigation

**Files:** Modify `apps/web/lib/api.ts`, `apps/web/app/page.tsx`; create `apps/web/app/admin/page.tsx`; docs `README.md`, `docs/architecture.md`, `docs/decisions/0009-admin-evaluation-dashboard.md`, plan notes.

- [x] Add API client types/function; `/admin` client page with auth/admin gate, loading/error/empty states, summary header, responsive per-run metric grid (accuracy, citation, refusal, stability, cost tokens/question, latency, total tokens/date/commit).
- [x] Add conditional `Quản trị` link in home nav when `user.is_admin`.
- [x] Update README quick start admin promotion SQL + dashboard URL, architecture endpoint/reports mount.
- [x] Web lint/typecheck/format/build; browser admin/non-admin/empty checks + 375/768/1280/1440 screenshots; detector `[]` + audit >=90 no P0/P1; commit.

### Task 4: Verify, review, PR, merge

- [x] Full local checks: ruff/format/mypy/pytest/fake smoke/compose config/web checks.
- [x] Cross-model review `opencode-go/qwen3.7-plus`; fix P0/P1; re-review once; push PR; CI green; update/close issue #26; merge.

## Implementation Notes and Verification

- `core/evaluation_reports.py` parses `*/report.json` under `EVAL_REPORTS_DIR` into `EvaluationRunSummary`, skips bad/missing files, sorts newest first by `generated_at`, and computes unweighted averages (`EvaluationAverages`). `Settings.eval_reports_dir` defaults to repo `evals/reports`, configurable via `EVAL_REPORTS_DIR`.
- `GET /admin/evaluation-runs` requires current user + `is_admin`; returns `{run_count, runs, averages}`. Unauthenticated 401; non-admin 403 `"Bạn không có quyền truy cập trang quản trị."`; missing directory returns empty list/null averages.
- Compose API mounts `./evals/reports:/app/evals/reports:ro` and sets `EVAL_REPORTS_DIR` default `/app/evals/reports`.
- `/admin` page shows access denied for non-admin, loading/error/retry/empty states, aggregate averages, and per-run cards with split/questions/runs, date/commit/provider/run id, accuracy/citation/refusal/stability/cost/latency, total tokens/USD. Home nav shows `Quản trị` only for admins. README documents promoting admin via SQL.
- Local verification: admin API tests + report loader tests pass; web lint/typecheck/format/build pass (`/admin` route built); browser verified admin report display (12 reports; latest dev routing run), unauthenticated `/admin` redirect to `/login`, non-admin access denied; screenshots 375/768/1280/1440 no overflow or sub-24px controls; detector `[]`; UI audit 19/20 (pre-existing favicon) no P0/P1.
- Full verification: `ruff check`/format pass (137 files), `mypy apps core evals tests` pass (93 source files), `pytest -q` **193 passed, 1 skipped**, fake-provider smoke 100%, `docker compose config --quiet` pass; web lint/typecheck/format/build pass.

## Accepted Risks and Shortcuts

- `shortcut: dashboard reads filesystem report files; deployments must mount/report EVAL_REPORTS_DIR. Malformed reports are skipped silently, not surfaced as an error list.`
- `shortcut: averages are unweighted means across reports, not pooled across individual question runs.`
- `shortcut: admin accounts are promoted manually via SQL; no admin self-service UI.`
