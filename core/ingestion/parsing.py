from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pymupdf
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph


@dataclass(frozen=True)
class ParsedPage:
    page_number: int
    text: str
    needs_ocr: bool = False


@dataclass(frozen=True)
class ParsedDocument:
    pages: list[ParsedPage]


def parse_pdf(path: Path) -> ParsedDocument:
    table_texts: dict[int, list[str]] = {}
    with pdfplumber.open(path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            extracted: list[str] = []
            for table in page.extract_tables():
                rows = [
                    " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                    for row in table
                    if any(cell for cell in row)
                ]
                if rows:
                    extracted.append("\n".join(rows))
            table_texts[page_number] = extracted

    pages: list[ParsedPage] = []
    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            raw_text = page.get_text("text").strip()
            tables = table_texts.get(page_number, [])
            if raw_text:
                text = raw_text
                if tables:
                    text = text + "\n\n" + "\n\n".join(tables)
                pages.append(ParsedPage(page_number=page_number, text=text, needs_ocr=False))
            elif tables:
                pages.append(
                    ParsedPage(page_number=page_number, text="\n\n".join(tables), needs_ocr=False)
                )
            else:
                pages.append(ParsedPage(page_number=page_number, text="", needs_ocr=True))
    return ParsedDocument(pages=pages)


def parse_docx(path: Path) -> ParsedDocument:
    document = Document(str(path))
    parts: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if text:
                parts.append(text)
        elif isinstance(block, Table):
            for row in block.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    return ParsedDocument(pages=[ParsedPage(page_number=1, text="\n".join(parts), needs_ocr=False)])


def parse_document(path: Path, file_type: str) -> ParsedDocument:
    if file_type == "pdf":
        return parse_pdf(path)
    if file_type == "docx":
        return parse_docx(path)
    raise ValueError(f"Unsupported document file type: {file_type}")
