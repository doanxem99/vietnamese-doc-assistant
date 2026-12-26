# 0012: Worker recovery, attempts, and safe failure state

## Context

A Redis/database restart could kill the worker and leave files stuck in `processing`; jobs were removed from Redis before work; large PDFs/embeddings/OCR could exhaust memory/time; English library exceptions leaked to users.

## Decision

- Add `files.ingestion_attempts` and `files.retryable` (migration 007). Each ingestion start increments attempts; recovery requeues `queued`/`processing` files with fewer than two attempts, marks files at two unfinished attempts failed, and skips duplicate queue entries on one worker (`shortcut:` single-worker requeue).
- Worker `run_forever` logs errors, sleeps, and recovers unfinished files. Production `main` runs each job in a child process with a 10-minute timeout; injected test workers run in-process.
- Parse PDF pages with pdfplumber page close, OCR at max 3,500 px with Tesseract timeout, fail files with no text using Vietnamese messages, store partial-page warnings, batch embeddings at 100 chunks, and reject Office archives whose unpacked size exceeds 200 MB before opening.
- Permanent failures set `retryable=false`; retry endpoint returns 409 and UI hides the retry button.
- Development Compose services use `restart: unless-stopped`.

## Consequences

- Existing files default to attempts 0/retryable true; retries reset attempts and retryable.
- Files without OCR text now fail instead of producing empty OCR chunks; scanned files require OCR engine or fail cleanly.
- In-process test mode differs from production child-process isolation by design for injectable fakes.
