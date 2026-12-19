# Issue 19: Data Cleaning Helper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Detect messy spreadsheet columns at ingestion, expose them through the API, and let the user confirm before a cleaned derived copy is generated and used.

**Architecture:** Profiling keeps detecting mixed date/number formats, but ingestion no longer writes clean copies automatically. A new confirmed-cleaning service function writes clean CSVs beside the stored upload on user action and records their paths in the profile. File API responses expose flattened problems and whether cleaning was applied. The compact Vietnamese confirmation appears inline in the sidebar file list.

**Tech Stack:** Python 3.12, FastAPI, pytest, pandas, Next.js 16, TypeScript, Tailwind CSS 4.

**Spec:** GitHub issue #19 and `PROJECT_BRIEF.md`; UI guidance from `PRODUCT.md`, `DESIGN.md`, and `impeccable` Operate mode.

**Plan path:** this document (approved by owner on 2026-12-19, native inline execution).

## Global Constraints

- The original uploaded file is never modified; clean CSVs are derived copies beside the upload.
- Clean copies are written only after explicit user confirmation (`POST /workspaces/{workspace_id}/files/{file_id}/clean`).
- Interface copy is Vietnamese. No emoji, no decorative icon clutter, compact layout.
- UI quality gate: impeccable audit score >= 90/100, no P0/P1 findings, verified at 375px, 768px, 1280px, and 1440px.
- Follow project CI locally: `ruff check`, `ruff format --check`, `mypy`, `pytest`, fake-provider smoke eval, and web lint/typecheck/format/build.

## Review Focus

- Uploading or ingesting a messy CSV must not create or use a clean copy before confirmation.
- Confirming cleaning must preserve original bytes and return updated `detected_problems`/`clean_applied`.
- Clean writes must stay inside the upload directory and handle xlsx sheets safely.
- API errors for non-spreadsheet, not-ready, missing, or cross-workspace files must be clear and non-destructive.
- UI confirmation must remain legible and compact at 375px and 768px without shifting sidebar overflow.

---

### Task 1: Detection without automatic cleaning + confirmed cleaning service

**Files:**
- Modify: `core/ingestion/pipeline.py` around lines 140-175
- Modify: `core/models.py` (`FileRecord` response fields)
- Modify: `core/agent/tools.py` / `core/agent/prompts.py` only if needed for profile contract (no code behavior change expected)
- Test: `tests/test_ingestion_worker.py`, `tests/test_workspace_api.py`

**Interfaces:**
- Produces: `FileRecord.detected_problems: list[str]` (computed from profile sheets, deduplicated in order)
- Produces: `FileRecord.clean_applied: bool` (true when every profile sheet has a non-empty `clean_csv_path`)
- Produces: `apply_spreadsheet_cleaning(conn: psycopg.Connection[Any], *, file_record: FileRecord, storage: FileStorage) -> dict[str, Any]` in `core/ingestion/pipeline.py`
- `process_ingestion_job` calls `profile_spreadsheet(path, file_record.file_type)` with no `clean_writer`; it stores `detected_problems` with `clean_csv_path = None`.

- [x] **Step 1: Write failing ingestion test change**

Update `test_csv_ingestion_reports_problems_without_cleaning`:
- after ingestion assert `sheet["detected_problems"]` contains date + amount problems,
- assert `sheet["clean_csv_path"] is None`,
- assert no clean CSV file exists next to the stored upload.

- [x] **Step 2: Run failing test**

Run: `.venv/bin/python -m pytest tests/test_ingestion_worker.py::test_csv_ingestion_reports_problems_without_cleaning -q`
Expected: FAIL because current ingestion auto-writes a clean copy.

- [x] **Step 3: Add FileRecord computed API fields**

In `core/models.py`, add Pydantic computed fields on `FileRecord`:
```python
@computed_field
@property
def detected_problems(self) -> list[str]: ...


@computed_field
@property
def clean_applied(self) -> bool: ...
```
Flatten `self.profile["sheets"][*]["detected_problems"]` where present, preserving first-seen order and removing duplicates. `clean_applied` is `bool(sheets) and all(sheet.get("clean_csv_path") for sheet in sheets)`.

- [x] **Step 4: Add confirmed cleaning function and stop automatic cleaning**

In `core/ingestion/pipeline.py`:
```python
def apply_spreadsheet_cleaning(
    conn: psycopg.Connection[Any],
    *,
    file_record: FileRecord,
    storage: FileStorage,
) -> dict[str, Any]:
```
Validate spreadsheet type; resolve stored path; write clean CSVs beside the upload using the existing safe sheet-name rule from current `write_clean_csv`; call `profile_spreadsheet(path, file_record.file_type, clean_writer=write_clean_csv)`; call `set_file_profile`; return profile dict. Remove `clean_writer` from ingestion path. Keep original file untouched.

- [x] **Step 5: Write failing confirmed-cleaning test**

In `tests/test_ingestion_worker.py`, add test that calls `apply_spreadsheet_cleaning` on ingested `expenses_2026.csv`, then:
- original upload bytes equal bytes before cleaning,
- returned/updated profile sheets have `clean_csv_path`,
- clean copy exists beside upload and `pd.read_csv` amount total equals `sum(row[3] for row in generate_expense_rows())`,
- dates are ISO `yyyy-mm-dd`.

- [x] **Step 6: Implement and verify**

Run:
`.venv/bin/python -m pytest tests/test_ingestion_worker.py tests/test_spreadsheet_profiling.py -q`
Expected: PASS.

---

### Task 2: Expose problems and expose confirmation endpoint

**Files:**
- Modify: `apps/api/routes/workspaces.py`
- Test: `tests/test_workspace_api.py`

**Interfaces:**
- `POST /workspaces/{workspace_id}/files/{file_id}/clean` -> `FileRecord` (HTTP 200)
  - 404 when workspace/file missing or cross-workspace
  - 409 when file is not a ready spreadsheet
  - on success, calls `apply_spreadsheet_cleaning`, commits, returns updated file record
- Existing `GET /workspaces/{workspace_id}/files` and `GET /workspaces/{workspace_id}/files/{file_id}` include `detected_problems` and `clean_applied`.

- [x] **Step 1: Write failing API tests**

In `tests/test_workspace_api.py`:
- upload/seed ready messy CSV with profile from `profile_spreadsheet` (no clean path); GET returns `detected_problems` non-empty and `clean_applied is False`.
- POST clean endpoint returns 200 with `clean_applied is True`, clean copy exists, original bytes unchanged, clean amounts/dates valid.
- POST clean for missing/cross-workspace returns 404; for non-spreadsheet or non-ready returns 409.

- [x] **Step 2: Run failing tests**

Run: `.venv/bin/python -m pytest tests/test_workspace_api.py -q`
Expected: FAIL with 404 since endpoint does not exist.

- [x] **Step 3: Implement endpoint**

Add route in `apps/api/routes/workspaces.py` using `get_file` and `apply_spreadsheet_cleaning`; catch file processing errors as HTTP 400 with Vietnamese message `Không thể làm sạch tệp`.

- [x] **Step 4: Run tests**

Run: `.venv/bin/python -m pytest tests/test_workspace_api.py tests/test_ingestion_worker.py -q`
Expected: PASS.

---

### Task 3: Compact Vietnamese confirmation UI

**Files:**
- Modify: `apps/web/lib/api.ts`
- Modify: `apps/web/app/page.tsx`
- Modify: `apps/web/components/WorkspaceSidebar.tsx`
- Optional create: `apps/web/components/CleaningProposal.tsx` if sidebar becomes noisy

**Interfaces:**
- `FileRecord` TS adds `detected_problems: string[]`, `clean_applied: boolean`.
- `cleanFile(workspaceId: string, fileId: string): Promise<FileRecord>` posts to `/workspaces/${workspaceId}/files/${fileId}/clean`.
- `WorkspaceSidebar` props add:
  - `onClean: (fileId: string) => Promise<void>`
  - `cleaningId: string | null`
- File row behavior when `status === "ready" && detected_problems.length > 0 && !clean_applied`:
  - inline amber panel with heading `Phát hiện lỗi định dạng`,
  - compact bulleted problems (max 3 visible with `+N` remainder if longer),
  - text `Làm sạch trên bản sao? Tệp gốc không bị thay đổi.`,
  - primary button `Làm sạch bản sao` (busy: `Đang làm sạch...`), secondary button `Giữ nguyên`.
  - `Giữ nguyên` hides proposal locally for that file without backend mutation.
- When `clean_applied` true and problems existed, show compact muted line `Đã làm sạch bản sao`.
- `page.tsx` adds `cleaningId` state and `handleClean`, refreshes files on success, sets error `Không làm sạch được tệp.` on failure.

- [x] **Step 1: Add API client and props/state wiring**

Update `lib/api.ts`, `page.tsx`, `WorkspaceSidebar.tsx` signatures as above.

- [x] **Step 2: Implement compact inline proposal**

Use existing tokens only: `bg-warn-bg`, `text-warn-ink`, `bg-accent`, `text-on-accent`, `border-line`, `bg-surface`, `text-muted`. Keep all targets >= 24px (buttons min-h-8 or min-h-11), visible focus states preserved, `role="group"` with aria-label, loading state disables both buttons. No modal, no icons.

- [x] **Step 3: Run web checks**

Run from `apps/web`:
`npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build`
Expected: all PASS.

---

### Task 4: UI quality gate, audit, and end-to-end verification

**Files:**
- Update docs `docs/impl/2026-12-19-issue-19-data-cleaning-helper.md` verification notes.

- [x] **Step 1: Run rendered app and viewport checks**

Start API + web (or use existing dev servers), load workspace with messy `expenses_2026.csv`, confirm proposal appears, verify `Giữ nguyên` hides it, confirm `Làm sạch bản sao` sends request, updates status to `Đã làm sạch bản sao`, and leaves original file unchanged. Check layouts at 375px, 768px, 1280px, 1440px.

- [x] **Step 2: Run impeccable detector and audit**

Run:
`C:\Users\ASUS\.config\opencode\skills\impeccable\scripts\impeccable.cmd detect --json apps\web\components\WorkspaceSidebar.tsx apps\web\app\page.tsx apps\web\lib\api.ts`
Then audit against `impeccable` audit criteria; fix findings; repeat until score >=90/100 and no P0/P1.

- [x] **Step 3: Full verification and record**

Run all CI checks locally:
- `.venv/bin/python -m ruff check .`
- `.venv/bin/python -m ruff format --check .`
- `.venv/bin/python -m mypy apps core evals tests`
- `.venv/bin/python -m pytest -q`
- `.venv/bin/python -m evals.run --provider fake --limit 10 --runs 1 --output-dir /tmp/eval-smoke`
- web lint/typecheck/format/build
- `docker compose config`

Record results, audit score, responsive notes, and known limitations in the implementation doc.

## Implementation Notes and Rulings

- Ruling: added FastAPI CORS middleware driven by `Settings.cors_origins` (`CORS_ORIGINS`, default `http://localhost:3000`) because the browser UI could not call the API from `http://localhost:3000` without CORS headers. Cost if wrong: one small config surface; default is local-only and needs `CORS_ORIGINS` updated for deployed origins.
- Confirmed cleaning reuses `_write_clean_csv` and `profile_spreadsheet(..., clean_writer=...)`; ingestion now profiles with no writer, so `detected_problems` are stored with `clean_csv_path = None`.
- `FileRecord` exposes computed `detected_problems` and `clean_applied` through every existing file response without including the full stored profile.
- `Giữ nguyên` hides the proposal locally for the session; no original file or database mutation.

## Verification Results

- Backend: `ruff check .`, `ruff format --check .`, `mypy apps core evals tests`, `pytest -q` -> 145 passed, 1 skipped (update with final run if count changes).
- Web: `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build` -> PASS.
- Compose: `docker compose config --quiet` -> PASS.
- Rendered UI checks through headless Edge/CDP at 375px, 768px, 1280px, 1440px: no horizontal overflow; proposal visible at all widths; `Giữ nguyên` hides proposal; `Làm sạch bản sao` updates to `Đã làm sạch bản sao`.
- Original uploaded `expenses_2026.csv` bytes unchanged after confirmed cleaning; clean CSV written beside the original and loadable by pandas.
- Impeccable detector: `impeccable detect --json` on changed UI files -> `[]` (no findings).
- Impeccable audit self-review: Accessibility 4/4, Performance 4/4, Theming 4/4, Responsive Design 4/4, Implementation Integrity 4/4 -> **20/20 (100/100)**, no P0/P1 findings. P3 note: proposal shows up to 3 problems with a `+N lỗi khác` count to keep the sidebar compact.

## Accepted Risks and Shortcuts

- `shortcut: decline ("Giữ nguyên") is local UI state only and not persisted; the proposal returns after reload — add server-side decline persistence if users report repeated prompts.`
- `shortcut: confirmed cleaning re-profiles the file without re-embedding summary chunks; summary chunks are unchanged by cleaning — re-run ingestion if profile-derived chunk content changes later.`
- `shortcut: UI has no frontend test runner; verification uses backend tests, lint/typecheck/build, detector, audit, and rendered viewport checks.`

## Completion Criteria

- Messy expense columns detected in synthetic data.
- App asks before fixing; no automatic clean copy on ingestion; original upload never modified.
- Backend tests cover detection, API exposure, and confirmed cleaning.
- UI quality gate >=90/100, no P0/P1, responsive checks at four widths.
- All CI checks pass, PR merged only after green CI.
