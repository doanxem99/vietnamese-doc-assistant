from __future__ import annotations

import re
from dataclasses import dataclass

from core.ingestion.normalization import normalize_text_nfc
from core.ingestion.parsing import ParsedDocument

MAX_CHUNK_CHARS = 1200
_NUMBER_TOKEN = r"(?:\d+(?:\.\d+)*|[IVXLCDM]+)"
_HEADING_RE = re.compile(
    rf"^(?:Điều\s+\d+[^\n]*|(?:CHƯƠNG|MỤC|PHẦN)\s+{_NUMBER_TOKEN}(?:\b|[.):])[^\n]*)$",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class ChunkInput:
    page_number: int | None
    section: str | None
    chunk_index: int
    content: str
    needs_ocr: bool = False


def _split_sections(text: str) -> list[tuple[str | None, str]]:
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return [(None, text)]
    sections: list[tuple[str | None, str]] = []
    prefix = text[: matches[0].start()].strip()
    if prefix:
        sections.append((None, prefix))
    for index, match in enumerate(matches):
        heading = match.group(0).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        sections.append((heading, body))
    return sections


def _split_long_text(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.splitlines():
        pieces = (
            [line]
            if len(line) <= max_chars
            else [line[start : start + max_chars] for start in range(0, len(line), max_chars)]
        )
        for piece in pieces:
            candidate = f"{current}\n{piece}".strip() if current else piece
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    parts.append(current)
                current = piece
    if current:
        parts.append(current)
    return parts


def chunk_document(document: ParsedDocument) -> list[ChunkInput]:
    chunks: list[ChunkInput] = []
    for page in document.pages:
        if page.needs_ocr:
            chunks.append(
                ChunkInput(
                    page_number=page.page_number,
                    section=None,
                    chunk_index=len(chunks),
                    content="",
                    needs_ocr=True,
                )
            )
            continue
        text = normalize_text_nfc(page.text).strip()
        if not text:
            chunks.append(
                ChunkInput(
                    page_number=page.page_number,
                    section=None,
                    chunk_index=len(chunks),
                    content="",
                    needs_ocr=True,
                )
            )
            continue
        for section, body in _split_sections(text):
            content = f"{section}\n{body}".strip() if section else body
            if not content:
                continue
            for piece in _split_long_text(content, MAX_CHUNK_CHARS):
                chunks.append(
                    ChunkInput(
                        page_number=page.page_number,
                        section=section,
                        chunk_index=len(chunks),
                        content=piece,
                        needs_ocr=False,
                    )
                )
    return chunks
