# Issue 88: Worker job resilience, limits, and safe failure messages

**Goal:** Recover/requeue unfinished ingestion jobs, bound attempts and job runtime, reduce PDF/OCR/embedding memory, store Vietnamese failure messages, reject oversized unpacked Office files, and restart dev services.

**Plan:** Issue #88 (Phase 3 fix task 5, reviewed at `9754239`).

**Files:** `apps/worker/main.py`, `core/queue.py`, `core/repository.py`, `core/ingestion/pipeline.py`, `core/ingestion/parsing.py`, `core/ingestion/ocr.py`, `core/models.py`/`apps/web` retry visibility (if permanent), migration `007`, `docker-compose.yml`, tests.

**Verification:** targeted worker/queue/sandbox/OCR tests; ruff/format/mypy; web checks if UI touched; CI python/web/compose green; cross-model review before PR.

**Accepted risks:** single-worker queue requeue is not multi-worker safe (documented `shortcut:`); isolated job child process only in production worker path; permanent failures marked non-retryable.

## Implementation Notes and Verification

- Migration 007 adds `ingestion_attempts` and `retryable`; retry resets attempts and rejects non-retryable failed files; UI hides retry when not retryable.
- Worker recovers unfinished files (requeue under 2 attempts, fail at 2), catches loop errors with recovery, production main runs isolated child process with 10-minute timeout; queue `enqueue_if_absent`.
- Pipeline maps failures to Vietnamese messages and retryable flags, batches embeddings 100, OCR max 3,500 px with Tesseract timeout, fails no-text files, stores partial OCR page count warning, checks Office unpacked size ≤200 MB, closes pdfplumber pages; dev Compose services restart unless-stopped.
- Tests: updated scanned-invoice no-OCR behavior test; added run_forever error continuation and recovery/attempt tests. Targeted pytest 28 passed; ruff/format/mypy pass; ESLint/tsc/prettier pass. Decision record 0012.
