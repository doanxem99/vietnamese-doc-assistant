# Issue 85: Spreadsheet values and CSV/Excel headers read correctly

**Goal:** Interpret Vietnamese/English spreadsheet text correctly, detect headers/separators/encodings and structural problems, expose cleaning preview, and give the agent raw CSV table files plus safe read instructions in the sandbox.

**Plan:** Issue #85 (Phase 3 fix task 2, reviewed at `9754239`).

**Files:**
- `core/ingestion/normalization.py`: strict number/date parsing and CSV decoding helpers.
- `core/ingestion/profiling.py`: column mode selection, problems, cleaning preview, raw table writer, header detection.
- `core/ingestion/table_paths.py` (new): shared table mount/prompt path and stem shortening.
- `core/ingestion/pipeline.py`: write raw table CSVs at ingestion and keep them on cleaning.
- `core/sandbox/runner.py`: allow `tables/` named data files.
- `core/agent/tools.py`, `core/agent/prompts.py`: mount raw/clean table CSVs at `/data/tables/...`, emit dtype read calls, compact JSON summary with 10k cap.
- `core/models.py`, `apps/web/lib/api.ts`, `apps/web/components/WorkspaceSidebar.tsx`: expose and show up to three before→after previews per column.
- `tests/test_spreadsheet_profiling.py`, `tests/test_normalization.py`, `tests/test_ingestion_worker.py`, `tests/test_prompts.py`, `tests/test_phase1_e2e.py`, `tests/test_sandbox.py`: updated/add tests.
- Decision record `docs/decisions/0011-*.md` for changed stored profile/table data.

**Verification:**
- Targeted pytest for normalization, spreadsheet profiling, ingestion worker, prompts, agent tools, phase1 e2e, sandbox.
- `ruff check .`, `ruff format --check .`, `mypy apps core evals tests`, web lint/typecheck/format/build if UI changed.
- CI python/web/compose green; cross-model review before PR.

**Accepted risks:**
- Existing uploaded spreadsheets lack raw table copies and use legacy paths until re-uploaded; documented in PR and decision record `0011-spreadsheet-table-copies.md`.
- Python number reader follows the specified vi/en column-mode rules and flags mixed columns rather than guessing.

## Implementation Notes and Verification

- New tests in `tests/test_spreadsheet_rules.py` cover all numeric/header/encoding/structural rows; updated `test_ingestion_worker`, `test_prompts`, `test_phase1_e2e`, `test_sandbox` for table copies, prompt dtype calls, and `/data/tables` mounts.
- Targeted pytest subset (spreadsheet rules/profiling/normalization, ingestion worker, prompts, agent loop, phase1 e2e, sandbox): 59+ passed after fixes; `ruff check`, `ruff format --check`, `mypy apps core evals tests` pass.
- UI sidebar shows up to three before → after values per column; `api.ts` type updated; ESLint/tsc/prettier pass. Next build was blocked locally by Turbopack spawning node pool (`No such file or directory`); CI web job covers build.
- Targeted final rerun after prompt dtype refinement: 30 passed (spreadsheet rules, prompts, ingestion worker, phase1 e2e); earlier combined subset 78 passed including sandbox/agent loop/profiling/normalization.
- Decision record: `docs/decisions/0011-spreadsheet-table-copies.md`.

