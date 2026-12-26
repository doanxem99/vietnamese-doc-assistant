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


def _page_has_large_image(page: pymupdf.Page) -> bool:
    page_width: float = float(page.rect.width)
    page_height: float = float(page.rect.height)
    page_area: float = page_width * page_height
    if page_area <= 0:
        return False
    image_area: float = 0.0
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = (float(value) for value in bbox)
        left = max(0.0, min(x0, x1))
        top = max(0.0, min(y0, y1))
        right = min(page_width, max(x0, x1))
        bottom = min(page_height, max(y0, y1))
        if right > left and bottom > top:
            image_area += (right - left) * (bottom - top)
    return bool(image_area >= 0.5 * page_area)


def parse_pdf(path: Path) -> ParsedDocument:
    table_texts: dict[int, list[str]] = {}
    with pdfplumber.open(path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            extracted: list[str] = []
            try:
                for table in page.extract_tables():
                    rows = [
                        " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                        for row in table
                        if any(cell for cell in row)
                    ]
                    if rows:
                        extracted.append("\n".join(rows))
            finally:
                page.close()
            table_texts[page_number] = extracted

    pages: list[ParsedPage] = []
    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            raw_text = page.get_text("text").strip()
            tables = table_texts.get(page_number, [])
            large_image = _page_has_large_image(page)
            if raw_text or tables:
                text_parts = [part for part in (raw_text, "\n\n".join(tables)) if part]
                text = "\n\n".join(text_parts)
                needs_ocr = len(raw_text) < 100 and large_image
                pages.append(ParsedPage(page_number=page_number, text=text, needs_ocr=needs_ocr))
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
