# 0002: Hybrid retrieval with reciprocal rank fusion

## Decision

Combine pgvector cosine similarity and PostgreSQL full-text search with reciprocal rank fusion (RRF, K=60). Keep the embedding column untyped so embedding models can change through environment variables.

## Why

Vector search handles paraphrases and Vietnamese semantics; full-text search boosts exact terms such as contract codes and names. RRF combines rankings without tuning weights per model.

## Consequences

Exact vector search is used instead of an ANN index until embedding dimensions are fixed. Passage text is truncated to 1,500 characters in search results; full text remains available through `read_pages` and `get_chunk`.
