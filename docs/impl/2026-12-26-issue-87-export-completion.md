# Issue 87: Calculation results, charts, exports, and artifact downloads

**Goal:** Raise/cut Python stdout cleanly with truncation signal, keep stderr tail, repair DOCX/PDF charts using real artifact paths, strip control chars, print Vietnam UTC+7 export time, make XLSX export type-aware from Task 2 readers/cleaned copies, and add clickable percent-encoded artifact downloads with attachment headers for non-images.

**Plan:** Issue #87 (Phase 3 fix task 4, reviewed at `9754239`).

**Files:**
- `core/sandbox/runner.py`: 4000-char complete-line stdout truncation + `stdout_truncated`, stderr tail.
- `core/agent/prompts.py` maybe read call only; no.
- `core/ingestion/profiling.py`: expose raw spreadsheet reader for export.
- `core/export.py`: chart name-first path, control-char stripping, UTC+7 date, type-aware XLSX writer preserving text/leading-zeros/formula-like strings.
- `apps/api/routes/workspaces.py`: artifact URL percent-encoding, attachment download for non-images, choose cleaned copy for export.
- `apps/web/components/ChatPanel.tsx`: clickable artifact links.
- Tests: runner stdout/stderr, export core/API real chart path, control chars, UTC+7, XLSX values, artifact download/encoding.

**Verification:** targeted pytest subset; ruff/format/mypy; web lint/tsc/prettier; CI python/web/compose green; cross-model review before PR.

**Accepted risks:** stdout truncation at last complete line can return fewer than 4,000 chars; charts use stored image files only; XLSX export is derived from cleaned copies when present.

## Implementation Notes and Verification

- Runner stdout limit 4,000 cut at last complete line with `stdout_truncated`; stderr keeps tail; tests updated in `tests/test_sandbox.py`.
- Exports: name-first chart lookup, control-char stripping, UTC+7 `Xuất ngày ... (giờ Việt Nam, UTC+7)`, Task 2 spreadsheet readers, cleaned copies when present, number conversion preserving `NA`/leading zeros/formula-like text as text; new tests in `tests/test_export_core.py` and real path fixture in `tests/test_export_api.py`.
- Artifacts: percent-encoded URLs, clickable links in ChatPanel, non-image attachment Content-Disposition; new API download test in `tests/test_export_api.py`.
- Local checks: targeted suite 54 passed (export core, sandbox, spreadsheet rules, verifier); ruff/format/mypy pass; ESLint/tsc/prettier pass. Export API tests run in CI.
