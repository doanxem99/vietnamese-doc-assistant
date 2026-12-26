# 0011: Spreadsheet table copies and raw-text searchable profiles

## Context

The phase 3 review found Vietnamese/English numeric text columns, CSV delimiters/encodings, title rows, and formula/merged-cell spreadsheets were misread, and sandbox calculations reread the original XLSX (slow) while prompts pointed at clean copies that only exist after optional cleaning. Existing data is synthetic sample data only.

## Decision

- Store every spreadsheet sheet at ingestion as UTF-8 CSV with a header on line 1 under `<workspace>/tables/<file_id>_<sheet>.csv`; profile field `table_csv_path` holds its relative storage path. After cleaning is confirmed, `run_python` mounts the clean copy at the same `/data/tables/<file stem>_<sheet>.csv` path; legacy profiles without `table_csv_path` keep legacy `/data/clean/...` or `/data/<file>` paths.
- Store `cleaning_preview` (up to three before → after values per column) in the sheet profile and expose it on file API responses for the sidebar cleaning box.
- Interpret text numbers by the vi/en column-mode rules, keep Excel typed numbers/dates, flag columns differing from plain pandas, and keep code-like zero-padded columns as text. Detect headers/delimiters/encodings, total rows, merged cells, formula cells without cached values, and mixed real/text dates.

## Consequences

- Existing uploaded spreadsheets need re-upload to receive `/data/tables/` copies and new profiles; old records keep working through legacy paths.
- The raw table copies increase per-workspace disk use by the CSV size of each sheet; account/workspace deletion removes them with the workspace directory.
- `EMBEDDING_MODEL` changes still require re-upload; prompts use the stored table paths and generated dtype read calls.
