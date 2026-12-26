# 0014: Original source text and search normalization

## Context

Ingestion replaced numbers and dates in `content` (`05/03/2026` -> `2026-03-05`, `1.200.000` -> `1200000`, `0.125` -> `0125`), so source citations showed altered text. Keyword search required every query word in one passage and could not match unaccented queries, file names, or section headings. Search also truncated passages at 1,000 characters while chunks stored up to 1,200.

## Decision

- Store original parsed text in Unicode NFC in `chunks.content`.
- Add `chunks.search_text` and stored `chunks.search_vector` (migration 008) with a GIN index. Build `search_text` in Python from the file name (literal and separator-split words), section, text with normalized numbers/dates, and an accent-stripped copy (`đ` -> `d`).
- Embed file name, section and original NFC content together.
- Build keyword queries with the same text normalization, drop question words, tokenize accented and unaccented variants, join tokens with OR using `plainto_tsquery`, and rank with `ts_rank_cd`.
- Keep `MAX_PASSAGE_CHARS = MAX_CHUNK_CHARS` (1,200). `read_pages` returns each page's `passage_ids`; the agent records them as seen citation evidence.
- Accept `Phần`, `Mục`, and `Chương` section headings only when followed by a number or roman numeral.
- Describe `file_filter` as a file name fragment (one customer's contract is one file).
- Show citation text with `whitespace-pre-wrap` so original dates, amounts, and line breaks remain visible.

## Consequences

- Existing uploaded files keep old normalized `content` and empty `search_text`/null `search_vector`; they must be re-uploaded to get original source text and keyword search.
- Query tokenization includes both whole hyphenated tokens (dates, codes) and their word parts, so normalized dates and file names match.
- `tsquery` uses `plainto_tsquery` per token to avoid operator injection from user input.
