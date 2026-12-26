from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import pandas as pd
import pymupdf
from docx import Document
from docx.shared import Inches
from PIL import Image

from core.agent.verifier import UNVERIFIED_ANSWER_NOTICE

FONT_DIR = Path(__file__).resolve().parents[1] / "evals" / "data" / "fonts"
PDF_FONT_REGULAR = FONT_DIR / "DejaVuSans.ttf"
PDF_FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"


@dataclass(frozen=True)
class ExportChart:
    name: str
    content: bytes


@dataclass(frozen=True)
class ExportMessage:
    role: Literal["user", "assistant"]
    content: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    charts: list[ExportChart] = field(default_factory=list)
    verifier_passed: bool | None = None
    limit_reached: bool = False


def _citation_line(index: int, citation: dict[str, Any]) -> str:
    file_name = str(citation.get("file_name") or "Tệp không rõ")
    parts = [f"[{index}] {file_name}"]
    page_number = citation.get("page_number")
    if page_number:
        parts.append(f"trang {page_number}")
    section = citation.get("section")
    if isinstance(section, str) and section.strip():
        parts.append(section.strip())
    header = " · ".join(parts)
    text = citation.get("text")
    if isinstance(text, str) and text.strip():
        return f"{header}: {text.strip()}"
    return header


def _role_label(role: str) -> str:
    return "Người dùng" if role == "user" else "Trợ lý"


def render_conversation_docx(
    title: str,
    created_at: datetime,
    messages: Sequence[ExportMessage],
) -> bytes:
    document = Document()
    document.core_properties.title = title
    document.add_heading(title, level=1)
    document.add_paragraph(f"Xuất ngày {created_at:%d/%m/%Y %H:%M} UTC")

    for message in messages:
        label = document.add_paragraph()
        label_run = label.add_run(_role_label(message.role))
        label_run.bold = True
        document.add_paragraph(message.content)
        if message.verifier_passed is False and not message.limit_reached:
            document.add_paragraph(UNVERIFIED_ANSWER_NOTICE)
        if message.citations:
            citation_heading = document.add_paragraph()
            citation_heading.add_run("Trích dẫn").bold = True
            for index, citation in enumerate(message.citations, start=1):
                document.add_paragraph(_citation_line(index, citation))
        for chart in message.charts:
            try:
                document.add_picture(BytesIO(chart.content), width=Inches(6))
            except Exception:
                document.add_paragraph(f"Không thể nhúng biểu đồ: {chart.name}")
            else:
                document.add_paragraph(chart.name)

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class _PdfLayout:
    page_width = 595.0
    page_height = 842.0
    margin = 42.0
    bottom = page_height - margin

    def __init__(self) -> None:
        self.document = pymupdf.open()
        self.regular = pymupdf.Font(fontfile=str(PDF_FONT_REGULAR))
        self.bold = pymupdf.Font(fontfile=str(PDF_FONT_BOLD))
        self.page: pymupdf.Page | None = None
        self.y = self.margin
        self._new_page()

    @property
    def content_width(self) -> float:
        return self.page_width - 2 * self.margin

    def _new_page(self) -> None:
        self.page = self.document.new_page(width=self.page_width, height=self.page_height)
        self.page.insert_font(fontname="F0", fontfile=str(PDF_FONT_REGULAR))
        self.page.insert_font(fontname="F1", fontfile=str(PDF_FONT_BOLD))
        self.y = self.margin

    def _wrap(self, text: str, font: pymupdf.Font, size: float) -> list[str]:
        if not text:
            return [""]
        lines: list[str] = []
        current = ""
        for word in text.split():
            if not current:
                current = word
                continue
            candidate = f"{current} {word}"
            if font.text_length(candidate, fontsize=size) <= self.content_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        wrapped: list[str] = []
        for line in lines:
            if font.text_length(line, fontsize=size) <= self.content_width:
                wrapped.append(line)
                continue
            piece = ""
            for character in line:
                candidate = piece + character
                if font.text_length(candidate, fontsize=size) > self.content_width and piece:
                    wrapped.append(piece)
                    piece = character
                else:
                    piece = candidate
            if piece:
                wrapped.append(piece)
        return wrapped or [""]

    def write(self, text: str, *, bold: bool = False, size: float = 10.0) -> None:
        font = self.bold if bold else self.regular
        fontname = "F1" if bold else "F0"
        leading = size * 1.4
        paragraphs = text.splitlines() or [""]
        for paragraph in paragraphs:
            for line in self._wrap(paragraph, font, size):
                if self.y + leading > self.bottom:
                    self._new_page()
                self.y += leading
                assert self.page is not None
                self.page.insert_text(
                    (self.margin, self.y - leading * 0.25),
                    line,
                    fontname=fontname,
                    fontsize=size,
                    color=(0.07, 0.15, 0.17),
                )
        self.y += 4

    def add_chart(self, chart: ExportChart) -> None:
        try:
            with Image.open(BytesIO(chart.content)) as image:
                width, height = image.size
        except Exception:
            self.write(f"Không thể hiển thị biểu đồ: {chart.name}", size=9)
            return
        if width <= 0 or height <= 0:
            return
        max_height = 340.0
        scale = min(self.content_width / width, max_height / height)
        draw_width = width * scale
        draw_height = height * scale
        if self.y + draw_height + 12 > self.bottom:
            self._new_page()
        assert self.page is not None
        rect = pymupdf.Rect(
            self.margin,
            self.y,
            self.margin + draw_width,
            self.y + draw_height,
        )
        self.page.insert_image(rect, stream=chart.content, keep_proportion=True)
        self.y += draw_height + 4
        self.write(chart.name, size=9)


def render_conversation_pdf(
    title: str,
    created_at: datetime,
    messages: Sequence[ExportMessage],
) -> bytes:
    layout = _PdfLayout()
    layout.write(title, bold=True, size=16)
    layout.write(f"Xuất ngày {created_at:%d/%m/%Y %H:%M} UTC", size=9)
    for message in messages:
        layout.write(_role_label(message.role), bold=True, size=11)
        layout.write(message.content, size=10)
        if message.verifier_passed is False and not message.limit_reached:
            layout.write(UNVERIFIED_ANSWER_NOTICE, size=9)
        if message.citations:
            layout.write("Trích dẫn", bold=True, size=10)
            for index, citation in enumerate(message.citations, start=1):
                layout.write(_citation_line(index, citation), size=9)
        for chart in message.charts:
            layout.add_chart(chart)
        layout.write("", size=4)
    data = layout.document.tobytes()
    layout.document.close()
    return bytes(data)


def _safe_sheet_name(name: str, fallback: str, used: set[str]) -> str:
    cleaned = "".join("-" if char in "[]:*?/\\" else char for char in name).strip()
    cleaned = (cleaned or fallback)[:31]
    candidate = cleaned
    counter = 2
    while candidate in used:
        suffix = f"_{counter}"
        candidate = f"{cleaned[: 31 - len(suffix)]}{suffix}"
        counter += 1
    used.add(candidate)
    return candidate


def render_table_xlsx(path: Path, file_type: str, default_sheet_name: str) -> bytes:
    if file_type == "csv":
        frames: list[tuple[str, pd.DataFrame]] = [
            (default_sheet_name, pd.read_csv(path, dtype=object))
        ]
    elif file_type == "xlsx":
        workbook_sheets = pd.read_excel(
            path,
            sheet_name=None,
            dtype=object,
            engine="openpyxl",
        )
        frames = list(workbook_sheets.items())
    else:
        raise ValueError(f"Unsupported table export type: {file_type}")

    buffer = BytesIO()
    used: set[str] = set()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for index, (sheet_name, frame) in enumerate(frames, start=1):
            safe_name = _safe_sheet_name(sheet_name, f"Sheet{index}", used)
            frame.to_excel(writer, sheet_name=safe_name, index=False)
    return buffer.getvalue()
