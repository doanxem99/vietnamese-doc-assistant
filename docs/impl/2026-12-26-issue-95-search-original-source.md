# Issue 95: Search finds the original source passage

**Goal:** Store original NFC text for source display, index normalized/unaccented search text with file name and section, drop question words from OR keyword queries, return up to full chunk length, expose `read_pages` passage ids as citation evidence, and restrict chapter/section headings to numbered or roman numerals.

**Plan:** Issue #95 (Phase 3 fix task 12, reviewed at `9754239`). Storage schema changes: migration `008_search_original_source.sql`; existing uploads must be re-uploaded.

**Files:** `core/ingestion/normalization.py`, `core/ingestion/chunking.py`, `core/ingestion/pipeline.py`, `core/models.py`, `core/repository.py`, `core/retrieval/hybrid.py`, `core/retrieval/tools.py`, `core/agent/loop.py`, `core/agent/tools.py`, `apps/web/components/CitationPanel.tsx`, `apps/api/migrations/008_search_original_source.sql`, tests, decision record 0014.

**Verification:** targeted pytest for normalization/search/retrieval/agent/ingestion, ruff/format/mypy, web checks, CI green, cross-model review before PR; owner dev evaluation requested/deferred until approval.

**Accepted risks:** Existing files require re-upload; existing chunk rows are not backfilled. Keyword queries are OR-based and may return broad candidates, ordered by `ts_rank_cd` and hybrid fusion. OCR still requires parsed text before indexing.

## Implementation Notes and Verification

- `chunking.py` stores original NFC text; `normalization.py` builds `search_text` with file name/separator words, section, normalized numbers/dates, and accent-stripped copy, and builds stopword-filtered query terms (including hyphenated tokens plus word parts).
- `pipeline.py` embeds file name + section + original content; `repository.py` stores NFC content, `search_text`, and `tsvector` search vector; migration 008 adds columns and GIN index.
- `hybrid.py` uses OR `plainto_tsquery` tokens ranked by `ts_rank_cd`; `MAX_PASSAGE_CHARS` now equals `MAX_CHUNK_CHARS` (1,200). `read_pages` returns `passage_ids`; agent accepts them as citation evidence; `file_filter` tool description updated.
- `CitationPanel` uses `whitespace-pre-wrap` to preserve lines in source text.
- Tests: normalization examples (`05/03/2026`, `1.200.000`, `0.125`, accents), heading rules, six dev lookup questions keyword retrieval, 12 template contracts keyword ranking, NFD stored as NFC, `read_pages` passage citations, ingestion original/search/embedding checks. Targeted 107 passed; ruff/format/mypy pass.
- Web: ESLint/tsc/Prettier/next build pass. Playwright checked the source panel against a seeded conversation: panel shows `05/03/2026`, `1.200.000`, `0.125`, `200.000.000` with 5 preserved lines (`white-space: pre-wrap`). No paid evaluation run. CI and cross-model review pending.
