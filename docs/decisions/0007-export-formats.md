# 0007: Report and table export formats

## Decision

- Conversation exports are generated server-side to DOCX with `python-docx` and to PDF with PyMuPDF using bundled DejaVu Sans fonts for Vietnamese text. Both include the conversation title/date, questions, answers, numbered citations (file/page/section/passage), and embedded image artifacts (charts) resolved from the workspace/run artifact directory.
- Spreadsheet files export to XLSX with pandas/openpyxl. CSV files become a one-sheet workbook; XLSX files preserve all sheet names and values (sheet names sanitized, truncated to Excel's 31-character limit).
- Export endpoints are owner-scoped like all workspace routes; artifact resolution rejects symlinks and paths outside the workspace/run artifact directory.

## Why

- Existing dependencies cover all formats; no new PDF library is needed.
- PyMuPDF's built-in fonts lack Vietnamese diacritics, so the DejaVu fonts already used for synthetic document generation are copied into the API image for PDF rendering.
- Server-side export preserves stored citations and chart images even when the browser session is reopened later; table export gives a consistent XLSX artifact for both CSV and XLSX inputs.

## Consequences

- Export content reflects persisted conversation messages and stored artifact files; missing/corrupt chart files are skipped or rendered as a placeholder rather than failing the whole export.
- PDF layout is a simple linear report with A4 pagination; complex table formatting inside PDFs is not attempted.
- Spreadsheet export reads and rewrites values through pandas; original formatting/formulas are not preserved.
