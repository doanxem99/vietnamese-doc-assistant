# Issue 98: Phase 3 polish

**Goal:** Finish the Phase 3 polish rows (mostly small UI/copy/accessibility fixes, dev Compose build/CORS wiring, evaluation run folders/averages, documentation, old-font warning) and list the deferred worker offload row with its reason.

**Plan:** Issue #98 (Phase 3 fix task 15, reviewed at `9754239`). No paid calls or cloud resources.

**Row status:**
- [x] `apps/web/app/page.tsx`: removed synthetic-data header line; privacy link named "Chính sách dữ liệu".
- [x] `apps/web/app/not-found.tsx`: Vietnamese 404 with home link and drawn SVG document icon.
- [x] `ConversationHistory.tsx`: two-line conversation titles with date/time.
- [x] `WorkspaceSidebar.tsx`: two-line file names with `title`; failed first, then newest; "Giữ nguyên" persisted in `localStorage` via `useSyncExternalStore`; hidden file input `tabIndex={-1}`.
- [x] `page.tsx`: citation number comes from clicked citation button/chip (callback carries number); reopened refusal messages keep refusal style from refusal prefix.
- [x] `ChatPanel.tsx`: answer text max `72ch`, long unbroken text wraps (`break-words`/`overflow-wrap:anywhere`) for answer, refusal and user text.
- [x] `account/page.tsx`: "Đăng xuất" offered in the header; removed from login card.
- [x] `globals.css`: added `--line-strong: #6f838a` (≥3:1 on surfaces) used on input/select/textarea borders.
- [x] `docker-compose.yml`: dev web build passes `NEXT_PUBLIC_API_URL` build arg; API gets `CORS_ORIGINS`.
- [x] `evals/run.py`: default output dir creates timestamped `provider-split-...` folder under `evals/reports`; explicit `--output-dir` unchanged. `core/evaluation_reports.py`: `fake` provider runs excluded from averages while still listed.
- [x] `core/retrieval/hybrid.py`: comment documenting re-upload requirement when `EMBEDDING_MODEL` changes; architecture note added.
- [x] `core/ingestion/parsing.py`: PDF legacy font detection (`.Vn...`, `VNI-...`) adds warning to `ParsedDocument.problems`; test creates a PDF with `.VnTime`.
- [ ] `apps/api/routes/workspaces.py:427`: moving large exports and spreadsheet cleaning to the worker **left out**. Reason: existing synchronous endpoints, UI download/clean flows, and tests rely on immediate HTTP responses; moving them to the Redis worker requires a new async operation job schema, status polling endpoints, artifact lifecycle and UI pending/error states. That is a separate architectural change beyond the small polish PR; documented as a known limitation/shortcut in architecture.

**Files:** web files above, `docker-compose.yml`, `evals/run.py`, `core/evaluation_reports.py`, `core/retrieval/hybrid.py`, `core/ingestion/parsing.py`, `docs/architecture.md`, tests (`test_polish_content.py`, `test_eval_runner.py`, `test_evaluation_reports.py`, `test_parsing_chunking.py`, `test_production_compose.py`).

**Verification:** targeted tests, full pytest, ruff/format/mypy, web ESLint/tsc/Prettier/Next build, impeccable detector on changed UI files, compose config, CI, cross-model review.

**Accepted risks:** synchronous exports/cleaning remain a worker-offload follow-up; localStorage remember is per-browser/file id; old-font detection flags `.vn`/`vni-` names conservatively.

## Implementation Notes and Verification

- UI rows implemented as listed; `WorkspaceSidebar` uses `useSyncExternalStore` over `localStorage` to avoid effect setState lint and hydration mismatch; `ConversationHistory` formats timestamps with `Intl.DateTimeFormat("vi-VN")`.
- Backend/scripts: eval default folder and fake-filter; parsing legacy-font warning; compose build args/CORS; hybrid re-upload comment; architecture notes.
- Verification: targeted tests 23 passed; full local suite `296 passed, 1 skipped`; `ruff check`/`ruff format --check`/`mypy apps core evals tests` pass; web ESLint/tsc/Prettier/Next build pass; impeccable detector returned `[]`; `docker compose config` and production compose config valid; Playwright checked custom Vietnamese 404 with SVG home link, privacy retention/provider copy, login input border computed `rgb(111, 131, 138)` (`--line-strong`) and "Chính sách dữ liệu" link.
