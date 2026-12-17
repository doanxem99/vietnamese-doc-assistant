# Issue 3: Generate synthetic document corpus

## Goal

Generate a reproducible, clearly synthetic Vietnamese document corpus in `evals/data` for ingestion, evaluation, and later OCR work.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #3.

## Files

| Path | Responsibility |
|---|---|
| `evals/__init__.py`, `evals/data/__init__.py` | Make evaluation data scripts importable |
| `evals/data/catalog.py` | Shared deterministic company, customer, supplier, product, and invoice facts |
| `evals/data/generate_documents.py` | Reproducible PDF, DOCX, and scanned-invoice generator |
| `evals/data/fonts/` | Bundled DejaVu Sans fonts with license for Vietnamese PDF text |
| `tests/test_generate_documents.py` | Generator tests for counts, content, page ranges, scanned-only PDFs, and determinism |
| `.gitignore` | Ignore generated sample output directory |
| `pyproject.toml` | Add PyMuPDF and python-docx dependencies |

## Interfaces

- `python -m evals.data.generate_documents [--output-dir PATH]`
- `generate_documents(output_dir: Path) -> list[Path]`
- Shared facts from `evals.data.catalog`: `CUSTOMERS`, `PRODUCTS`, `SUPPLIER`, `INVOICES`, `COMPANY`.

## Output files

- 3 customer contract PDFs, 4 to 8 pages each.
- 1 supplier contract DOCX.
- 1 price-list PDF with 80 products in tables.
- 1 internal policy PDF.
- 5 image-only scanned invoice PDFs with no text layer.

## Tasks

1. [x] Write failing tests for generated files, contract page range/content, price-list products, supplier DOCX, policy sections, image-only invoices, and deterministic output.
2. [x] Implement shared catalog and document generator until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: all tests pass, including 8 new document generator tests.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Generated PDFs contain Vietnamese diacritics using bundled DejaVu Sans fonts.
- The 5 invoice PDFs contain one image per page and no extractable text.
- Two independent generation runs produce byte-identical files.

## Accepted risks and shortcuts

- Generated files are reproducible outputs, not committed data; the generator is the source of truth.
- Font files are bundled to keep Vietnamese PDF output stable across Linux and Windows hosts.
- Scanned invoices are image-only renderings, not real scans; phase 2 OCR will treat them as scanned pages.
