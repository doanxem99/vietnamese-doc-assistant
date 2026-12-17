# Issue 18: OCR for scanned pages and PDF table extraction

## Goal

Make scanned Vietnamese PDF pages searchable through OCR fallback while keeping PDF table extraction and page numbers.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #18.

## Files

- `core/ingestion/ocr.py`: OCR engine protocol, Tesseract Vietnamese engine, availability factory.
- `core/ingestion/pipeline.py`: OCR fallback applied only to pages with `needs_ocr=true`; page numbers preserved.
- `apps/worker/main.py`: passes the default OCR engine when Tesseract is available.
- `infra/Dockerfile.worker`: installs `tesseract-ocr` and `tesseract-ocr-vie`.
- `tests/test_ingestion_worker.py`: fake-OCR integration test for a scanned invoice.
- `pyproject.toml`: adds `pytesseract` and `pillow`.

## Behavior

- PDF table extraction remains in `core/ingestion/parsing.py` via pdfplumber.
- OCR runs only when a page has no text layer and an OCR engine is supplied.
- OCR failure falls back to the existing empty `needs_ocr` chunk.
- OCR text is chunked and embedded like normal page text, preserving page number.

## Verification

- Backend pytest/ruff/mypy pass.
- Fake OCR test proves scanned invoice becomes a normal searchable chunk with embedding.
- Docker worker image installs Vietnamese Tesseract data.

## Accepted risks and shortcuts

- Tesseract is not installed in the local WSL host, so the real OCR binary path is not exercised locally; CI Compose builds the worker image with Tesseract.
- OCR quality on synthetic invoice scans still needs a real phase 2 evaluation run.
