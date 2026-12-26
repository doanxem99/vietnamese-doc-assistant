# Issue 94: Complete Word import and Word citation labels

**Goal:** Extract every DOCX `w:t` (including insertions, deletions, text boxes), skip `w:moveFrom` and duplicate `mc:AlternateContent` branches, walk nested tables and merged cells once, dedupe headers/footers, compute decimal/letter/roman automatic numbering with unsupported formats reported as file problems, and show section headings instead of page numbers for Word citations while keeping stored page value `1`.

**Plan:** Issue #94 (Phase 3 fix task 11, reviewed at `9754239`). No new dependencies or storage schema changes. Existing uploaded Word files must be re-uploaded to benefit from the improved parser and automatic numbering.

**Files:** `core/ingestion/parsing.py`, `core/ingestion/pipeline.py`, `core/retrieval/hybrid.py`, `core/export.py`, `apps/api/routes/workspaces.py`, `apps/web/lib/api.ts`, `apps/web/components/ChatPanel.tsx`, `apps/web/components/CitationPanel.tsx`, `docs/decisions/0013-docx-complete-import-and-citations.md`, tests, implementation record.

**Verification:** targeted pytest for complex DOCX extraction, numbering, unsupported problem on ready file, Word exports, retrieval/history; ruff/format/mypy; web ESLint/tsc/Prettier/build; CI green; cross-model review before PR.

**Accepted risks:** lightweight numbering supports decimal, lower/upper letter and lower/upper roman levels only; other formats leave text intact and set file `error_message`; header/footer parts are added once in package relationship order; DOCX remains single logical page `1` for schema/grading compatibility.

## Implementation Notes and Verification

- `core/ingestion/parsing.py` now walks DOCX XML blocks directly: `w:t`/`w:delText` under paragraphs including `w:ins`, `w:del` and text boxes; skips `w:moveFrom`; uses only first `mc:Choice` (fallback `mc:Fallback`) for `mc:AlternateContent`; recurses nested tables; skips vertical-merge continuation cells; extracts each unique header/footer part once.
- Resolves numbering from `numbering.xml` and paragraph/style `numPr` with per-`numId` counters and `lvlText` substitution for decimal, lower/upper letter and lower/upper roman; unsupported formats recorded in `ParsedDocument.problems`, merged into ready file `error_message` by pipeline.
- Added `file_type` to retrieved chunks/citation payloads and kept stored Word `page_number=1`; chat chips, source panel, DOCX and PDF exports detect Word citations by `file_type` or `.docx` name and show the section heading instead of "trang 1".
- Tests: complex DOCX builder covering tracked changes/deletions/moved text, duplicated alternate text box, horizontal/vertical merged cells, nested table, deduped header/footer, decimal/letter/roman numbering and bullet problem; Word export citations; pipeline problem saved on ready file; targeted parsing/export/ingestion/retrieval/history 24+ passed; ruff/format/mypy pass; web ESLint/tsc/Prettier pass. CI and cross-model review pending.
