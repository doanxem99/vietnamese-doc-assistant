# Issue 4: Generate synthetic spreadsheet corpus

## Goal

Generate a reproducible, clearly synthetic spreadsheet corpus in `evals/data` that shares customers and products with the synthetic documents.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #4.

## Files

| Path | Responsibility |
|---|---|
| `evals/data/catalog.py` | Add customer codes shared by documents and spreadsheets |
| `evals/data/generate_spreadsheets.py` | Reproducible XLSX and CSV generator |
| `tests/test_generate_spreadsheets.py` | Tests for sheets, row counts, columns, messy formats, labels, joins, and determinism |
| `pyproject.toml` | Add pandas and openpyxl runtime dependencies for ingestion and generation |

## Interfaces

- `python -m evals.data.generate_spreadsheets [--output-dir PATH]`
- `generate_spreadsheets(output_dir: Path) -> list[Path]`
- Output files: `sales_2026.xlsx`, `expenses_2026.csv`, `inventory.xlsx`.

## Data rules

- `sales_2026.xlsx` has 2 sheets: `Đơn hàng` with 3,000 rows and columns `Ngày đặt`, `Khách hàng`, `Mã hàng`, `Số lượng`, `Đơn giá`; and `Khách hàng` with customer codes and names. Synthetic label appears in the `Khách hàng` sheet.
- `expenses_2026.csv` has 600 rows with mixed date formats (`dd/mm/yyyy`, `yyyy-mm-dd`, `dd-mm-yyyy`) and mixed amount formats (`1.200.000`, `1.200.000 đ`, `1200000`). A `Nguồn dữ liệu` column labels every row synthetic.
- `inventory.xlsx` has `Tồn kho` with stock by product code and warehouse, plus `Thông tin` with the synthetic label.
- Product codes and customer names come from the shared catalog; fixed seeds make output reproducible.

## Tasks

1. [x] Write failing tests for output files, sales sheets/rows/columns, expense row count and messy formats, inventory stock rows, synthetic labels, shared catalog values, and byte reproducibility.
2. [x] Implement spreadsheet generator and zip normalization until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 26 passed, 1 skipped (live LLM opt-in).
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- pandas reads every generated workbook; tests cover 3,000 sales rows, 600 expense rows with mixed date and amount formats, and 240 inventory rows across 3 warehouses.
- Two independent generation runs produce byte-identical XLSX and CSV files.
- Shared Office zip normalization now fixes `docProps/core.xml` timestamps for both DOCX and XLSX outputs.

## Accepted risks and shortcuts

- Synthetic spreadsheet files are generated outputs, not committed data.
- Sales prices use catalog unit prices without per-order discounts; discount logic belongs to evaluation questions and reference calculations.
