# Issue 8: Hybrid retrieval and document tools

## Goal

Add workspace-scoped hybrid search combining pgvector similarity and PostgreSQL full-text search, plus the `list_files`, `search_documents`, `read_pages`, and `describe_table` tools.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #8.

## Files

| Path | Responsibility |
|---|---|
| `core/retrieval/hybrid.py` | Hybrid RRF retrieval, chunk detail lookup, and workspace isolation |
| `core/retrieval/tools.py` | `list_files`, `search_documents`, `read_pages`, `describe_table` tool functions and models |
| `core/retrieval/__init__.py` | Public exports |
| `apps/api/migrations/003_retrieval.sql` | PostgreSQL full-text GIN index |
| `tests/test_hybrid_retrieval.py` | Hybrid ranking, workspace isolation, filters, empty results, truncation, chunk resolution |
| `tests/test_retrieval_tools.py` | Tool input/output contracts, page reading, table descriptions, truncation |

## Interfaces

- `HybridRetriever(conn, embedder).search(workspace_id, query, file_filter=None, limit=5) -> list[RetrievedChunk]`
- `get_chunk(conn, workspace_id=..., chunk_id=...) -> RetrievedChunk | None`
- `search_documents(conn, workspace_id, embedder, query, file_filter=None, limit=5) -> list[RetrievedChunk]`
- `list_files(conn, workspace_id) -> list[FileInfo]`
- `read_pages(conn, workspace_id, file, page_start, page_end) -> list[PageText]`
- `describe_table(conn, workspace_id, file, sheet) -> TableDescription`

## Rules

- Every SQL query includes `workspace_id`; another workspace's file/chunk is invisible.
- Hybrid ranking uses reciprocal rank fusion of vector top-K and full-text top-K.
- Search results include chunk id, file id/name, page number, section, text, score, and OCR flag.
- Passages are truncated to 1,500 characters in search results; `get_chunk` returns full text.
- `describe_table` returns at most 20 sample rows and reports detected problems.
- Empty query returns no results; file filters match original filename case-insensitively.

## Tasks

1. [x] Write failing tests for hybrid ranking, workspace isolation, file filters, empty results, passage truncation, chunk resolution, and each tool contract.
2. [x] Implement retrieval, migration, and tools until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 78 passed, 1 skipped (live LLM opt-in) with PostgreSQL/pgvector and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Tests prove keyword boost changes hybrid ranking, cross-workspace access returns nothing, filename filters work, search passages truncate at 1,500 characters, and cited chunk ids resolve to file/page/section/full text.
- Tool tests cover `list_files`, `search_documents`, `read_pages`, and `describe_table`, including 20-row sample limit and workspace-scoped errors.

## Accepted risks and shortcuts

- Exact vector search is used because the embedding column is untyped to allow model swaps; add an ANN index once embedding dimensions are fixed.
- File filters match a case-insensitive filename substring.
- `describe_table` detected problems remain empty until the phase 2 data-cleaning helper adds richer detection.
