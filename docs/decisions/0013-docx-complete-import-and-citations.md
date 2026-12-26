# 0013: Complete DOCX import and Word citation display

## Context

The phase 3 review found `parse_docx` used only top-level `Paragraph.text`/`Table` rows, which dropped tracked changes, text boxes, nested tables, merged-cell handling, headers/footers and automatic numbering. Word citations also displayed the stored single page value as "trang 1".

## Decision

- Parse document XML blocks directly with python-docx/lxml: collect `w:t`/`w:delText` under paragraphs including `w:ins`, `w:del`, text boxes; skip `w:moveFrom`; read only the first `mc:Choice` (else `mc:Fallback`) in `mc:AlternateContent`; recurse nested tables, skip vertical-merge continuation cells, and add each unique header/footer part once.
- Resolve numbering `numPr` directly or through paragraph styles, maintain per-`numId` level counters, support `decimal`, `lowerLetter`, `upperLetter`, `lowerRoman`, `upperRoman` level formats with `lvlText` substitution, and record unsupported formats in `ParsedDocument.problems` -> ready file `error_message`.
- Keep chunk page number `1` for Word files to preserve the question schema and citation grading (`q007`, `q008`). Citation payloads include `file_type`; chat, source panel and DOCX/PDF exports infer Word files by `file_type` or `.docx` filename and show the section heading instead of a page.

## Consequences

- Existing DOCX uploads must be re-uploaded to get complete text, automatic numbering and section headings; no storage schema or path migration is required.
- Unsupported automatic numbering formats leave paragraph text readable and store a warning on the file.
- PDF citations keep page + section display; Word citations omit page numbers everywhere while stored `page_number` stays `1`.
