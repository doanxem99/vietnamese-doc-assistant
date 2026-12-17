# Issue 7: Ingestion worker for parsing, chunking, profiling, and embeddings

## Goal

Consume Redis ingestion jobs in the worker, parse PDFs/DOCX and spreadsheets, preserve page numbers and sections, normalize Vietnamese numbers/dates, profile sheets, embed chunks, and store everything with safe failure handling.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #7.

## Files

| Path | Responsibility |
|---|---|
| `core/ingestion/normalization.py` | Vietnamese number/date parsing and text normalization |
| `core/ingestion/parsing.py` | PyMuPDF + pdfplumber PDF parsing and python-docx parsing |
| `core/ingestion/chunking.py` | Page-aware section chunking with size limits and OCR flags |
| `core/ingestion/profiling.py` | pandas/openpyxl spreadsheet profiling and sheet summary chunks |
| `core/ingestion/pipeline.py` | Transactional ingestion pipeline, embedding, status updates, JSON logs |
| `apps/worker/main.py` | Redis consumer loop and `Worker.process_next_job` |
| `core/repository.py` | Replace chunks and store spreadsheet profile |
| `core/models.py` | `ChunkInsert` model |
| `apps/api/migrations/002_ingestion.sql` | Add `files.profile` and `chunks.needs_ocr` |
| `tests/test_normalization.py` | Number/date/text normalization tests |
| `tests/test_parsing_chunking.py` | PDF/DOCX parsing, table extraction, OCR marking, page-aware chunking tests |
| `tests/test_spreadsheet_profiling.py` | Workbook/CSV profiling and summary chunk tests |
| `tests/test_ingestion_worker.py` | End-to-end worker job tests with real DB, Redis, and fake embedder |
| `pyproject.toml` | Add pdfplumber dependency and mypy override for untyped parsing calls |

## Pipeline behavior

1. Worker dequeues a job with `file_id` and `workspace_id`.
2. Mark file `processing`; parse document or profile spreadsheet.
3. Normalize Vietnamese dotted amounts and day-first dates in document text.
4. Chunk documents by section while keeping page numbers; scanned pages get `needs_ocr=true` with empty content.
5. Embed non-empty chunks through `Embedder` and store vectors in `chunks`.
6. In one transaction, replace old chunks, store spreadsheet profile JSON, and mark file `ready`.
7. On failure, roll back partial chunks, mark file `failed` with a clear reason, and log structured JSON with a run id.

## Tasks

1. [x] Write failing tests for normalization, parsing, chunking, profiling, worker success/failure, scanned pages, profile persistence, and JSON logs.
2. [x] Implement ingestion modules, repository changes, migration, and worker until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 69 passed, 1 skipped (live LLM opt-in) with PostgreSQL/pgvector and Redis.
- Fixed Redis blocking timeout race by disabling the client socket timeout for BLPOP; worker stays alive when the queue is empty.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Tests cover Vietnamese number/date normalization, PDF/DOCX parsing, pdfplumber table extraction, page-aware chunking, OCR flags, spreadsheet profiling, Redis job consumption, embedding storage, spreadsheet profile persistence, failed-job rollback, and JSON logs with a shared run id.
- Spreadsheet profiling detects a synthetic banner row and uses the next row as headers.

## Accepted risks and shortcuts

- DOCX files have no reliable page numbers; all DOCX chunks use page 1.
- OCR is phase 2; phase 1 stores empty `needs_ocr` chunks for image-only pages.
- Embedding batches are sent as one request per file for now.
