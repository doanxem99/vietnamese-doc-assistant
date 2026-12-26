from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pdfplumber
import pymupdf
from docx import Document

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
W = f"{{{W_NS}}}"
MC = f"{{{MC_NS}}}"

_BLOCK_WRAPPERS = {
    W + "sdt",
    W + "sdtContent",
    W + "customXml",
    W + "ins",
    W + "del",
    W + "moveTo",
}
_ROW_WRAPPERS = {W + "sdt", W + "sdtContent", W + "customXml"}
_SUPPORTED_NUMBER_FORMATS = {
    "decimal",
    "lowerLetter",
    "upperLetter",
    "lowerRoman",
    "upperRoman",
}
_NUMBER_TOKEN_RE = re.compile(r"%(\d)")
_ROMAN_PAIRS = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


@dataclass(frozen=True)
class ParsedPage:
    page_number: int
    text: str
    needs_ocr: bool = False


@dataclass(frozen=True)
class ParsedDocument:
    pages: list[ParsedPage]
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _NumberingLevel:
    fmt: str
    start: int
    template: str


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


LEGACY_FONT_PROBLEM = (
    "Phông chữ cũ (.Vn..., VNI-...) có thể làm chữ nhập vào bị lỗi. "
    "Nên chuyển tệp sang phông Unicode hoặc thử OCR."
)


def _is_legacy_font_name(name: str) -> bool:
    lowered = name.casefold()
    return ".vn" in lowered or "vni-" in lowered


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
    legacy_fonts: set[str] = set()
    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            for font in page.get_fonts(full=True):
                for value in font:
                    if isinstance(value, str) and _is_legacy_font_name(value):
                        legacy_fonts.add(value)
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
    problems = [LEGACY_FONT_PROBLEM] if legacy_fonts else []
    return ParsedDocument(pages=pages, problems=problems)


def _effective_children(element: Any) -> list[Any]:
    children: list[Any] = []
    for child in element:
        tag = getattr(child, "tag", None)
        if not isinstance(tag, str):
            continue
        if tag == W + "moveFrom":
            continue
        if tag == MC + "AlternateContent":
            branch = child.find(MC + "Choice")
            if branch is None:
                branch = child.find(MC + "Fallback")
            if branch is not None:
                children.extend(_effective_children(branch))
            continue
        children.append(child)
    return children


def _collect_text(element: Any, out: list[str]) -> None:
    for child in _effective_children(element):
        tag = child.tag
        if tag in {W + "t", W + "delText"}:
            if child.text:
                out.append(child.text)
        elif tag == W + "p":
            before = len(out)
            _collect_text(child, out)
            if len(out) > before:
                out.append(" ")
        else:
            _collect_text(child, out)


def _iter_blocks(container: Any) -> list[tuple[str, Any]]:
    blocks: list[tuple[str, Any]] = []
    for child in _effective_children(container):
        tag = child.tag
        if tag == W + "p":
            blocks.append(("p", child))
        elif tag == W + "tbl":
            blocks.append(("tbl", child))
        elif tag in _BLOCK_WRAPPERS:
            blocks.extend(_iter_blocks(child))
    return blocks


def _iter_table_rows(container: Any) -> list[Any]:
    rows: list[Any] = []
    for child in _effective_children(container):
        tag = child.tag
        if tag == W + "tr":
            rows.append(child)
        elif tag in _ROW_WRAPPERS:
            rows.extend(_iter_table_rows(child))
    return rows


def _iter_row_cells(row: Any) -> list[Any]:
    cells: list[Any] = []
    for child in _effective_children(row):
        tag = child.tag
        if tag == W + "tc":
            cells.append(child)
        elif tag in _ROW_WRAPPERS:
            cells.extend(_iter_row_cells(child))
    return cells


def _is_vertical_merge_continuation(cell: Any) -> bool:
    properties = cell.find(W + "tcPr")
    if properties is None:
        return False
    merge = properties.find(W + "vMerge")
    if merge is None:
        return False
    value = merge.get(W + "val")
    return not (isinstance(value, str) and value == "restart")


def _format_letter_number(value: int, *, upper: bool) -> str:
    if value <= 0:
        return str(value)
    base = 65 if upper else 97
    chars: list[str] = []
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        chars.append(chr(base + remainder))
    return "".join(reversed(chars))


def _format_roman_number(value: int, *, upper: bool) -> str:
    if value <= 0:
        return str(value)
    remaining = value
    parts: list[str] = []
    for amount, symbol in _ROMAN_PAIRS:
        while remaining >= amount:
            parts.append(symbol)
            remaining -= amount
    text = "".join(parts)
    return text if upper else text.lower()


def _format_numbering_value(value: int, fmt: str) -> str:
    if fmt == "decimal":
        return str(value)
    if fmt == "lowerLetter":
        return _format_letter_number(value, upper=False)
    if fmt == "upperLetter":
        return _format_letter_number(value, upper=True)
    if fmt == "lowerRoman":
        return _format_roman_number(value, upper=False)
    if fmt == "upperRoman":
        return _format_roman_number(value, upper=True)
    return str(value)


def _parse_level(element: Any, default_ilvl: int = 0) -> tuple[int, _NumberingLevel]:
    ilvl_raw = element.get(W + "ilvl")
    ilvl = int(ilvl_raw) if ilvl_raw is not None else default_ilvl
    fmt_el = element.find(W + "numFmt")
    fmt = fmt_el.get(W + "val") if fmt_el is not None else "decimal"
    if not isinstance(fmt, str):
        fmt = "decimal"
    start_el = element.find(W + "start")
    start = 1
    if start_el is not None:
        raw_start = start_el.get(W + "val")
        if raw_start is not None:
            try:
                start = int(raw_start)
            except ValueError:
                start = 1
    template_el = element.find(W + "lvlText")
    template = f"%{ilvl + 1}."
    if template_el is not None:
        raw_template = template_el.get(W + "val")
        if raw_template is not None:
            template = raw_template
    return ilvl, _NumberingLevel(fmt=fmt, start=start, template=template)


class _DocxNumbering:
    def __init__(self, document: Any) -> None:
        self.problems: list[str] = []
        self._levels_by_num: dict[str, dict[int, _NumberingLevel]] = {}
        self._style_defs: dict[str, tuple[str | None, str | None, int | None]] = {}
        self._resolved_styles: dict[str, tuple[str | None, int | None]] = {}
        self._counters: dict[tuple[str, int], int] = {}
        self._load_numbering(document)
        self._load_styles(document)

    def _add_problem(self, message: str) -> None:
        if message not in self.problems:
            self.problems.append(message)

    def _load_numbering(self, document: Any) -> None:
        try:
            root = document.part.numbering_part.element
        except (AttributeError, KeyError, NotImplementedError, ValueError):
            return
        abstracts: dict[str, dict[int, _NumberingLevel]] = {}
        for abstract in root.findall(W + "abstractNum"):
            abstract_id = abstract.get(W + "abstractNumId")
            if abstract_id is None:
                continue
            levels: dict[int, _NumberingLevel] = {}
            for lvl in abstract.findall(W + "lvl"):
                ilvl, level = _parse_level(lvl)
                levels[ilvl] = level
            abstracts[abstract_id] = levels
        for num in root.findall(W + "num"):
            num_id = num.get(W + "numId")
            if num_id is None:
                continue
            abstract_ref = num.find(W + "abstractNumId")
            if abstract_ref is None:
                continue
            abstract_id = abstract_ref.get(W + "val")
            if abstract_id is None or abstract_id not in abstracts:
                continue
            levels = dict(abstracts[abstract_id])
            for override in num.findall(W + "lvlOverride"):
                ilvl_raw = override.get(W + "ilvl")
                if ilvl_raw is None:
                    continue
                try:
                    ilvl = int(ilvl_raw)
                except ValueError:
                    continue
                base = levels.get(ilvl, _NumberingLevel("decimal", 1, f"%{ilvl + 1}."))
                start_value = base.start
                start_override = override.find(W + "startOverride")
                if start_override is not None:
                    raw = start_override.get(W + "val")
                    if raw is not None:
                        with contextlib.suppress(ValueError):
                            start_value = int(raw)
                lvl_override = override.find(W + "lvl")
                if lvl_override is not None:
                    parsed_ilvl, parsed_level = _parse_level(lvl_override, ilvl)
                    levels[parsed_ilvl] = parsed_level
                else:
                    levels[ilvl] = _NumberingLevel(
                        fmt=base.fmt,
                        start=start_value,
                        template=base.template,
                    )
            self._levels_by_num[num_id] = levels

    def _load_styles(self, document: Any) -> None:
        try:
            root = document.styles.element
        except (AttributeError, KeyError, NotImplementedError, ValueError):
            return
        for style in root.findall(W + "style"):
            style_id = style.get(W + "styleId")
            if style_id is None:
                continue
            based_el = style.find(W + "basedOn")
            based_on = based_el.get(W + "val") if based_el is not None else None
            num_id: str | None = None
            ilvl: int | None = None
            ppr = style.find(W + "pPr")
            if ppr is not None:
                numpr = ppr.find(W + "numPr")
                if numpr is not None:
                    num_id_el = numpr.find(W + "numId")
                    if num_id_el is not None:
                        num_id = num_id_el.get(W + "val")
                    ilvl_el = numpr.find(W + "ilvl")
                    if ilvl_el is not None:
                        raw = ilvl_el.get(W + "val")
                        if raw is not None:
                            try:
                                ilvl = int(raw)
                            except ValueError:
                                ilvl = None
            self._style_defs[style_id] = (
                based_on if isinstance(based_on, str) else None,
                num_id,
                ilvl,
            )
        for style_id in self._style_defs:
            self._resolve_style(style_id, set())

    def _resolve_style(
        self,
        style_id: str,
        seen: set[str],
    ) -> tuple[str | None, int | None]:
        if style_id in self._resolved_styles:
            return self._resolved_styles[style_id]
        if style_id in seen:
            return None, None
        seen.add(style_id)
        info = self._style_defs.get(style_id)
        if info is None:
            return None, None
        based_on, num_id, ilvl = info
        if num_id is None and based_on is not None:
            parent_num, parent_ilvl = self._resolve_style(based_on, seen)
            num_id = parent_num
            if ilvl is None:
                ilvl = parent_ilvl
        self._resolved_styles[style_id] = (num_id, ilvl)
        return num_id, ilvl

    def prefix_for(self, paragraph: Any) -> str | None:
        ppr = paragraph.find(W + "pPr")
        direct_num_id: str | None = None
        direct_ilvl: int | None = None
        style_id: str | None = None
        if ppr is not None:
            style_el = ppr.find(W + "pStyle")
            if style_el is not None:
                raw_style = style_el.get(W + "val")
                if isinstance(raw_style, str):
                    style_id = raw_style
            numpr = ppr.find(W + "numPr")
            if numpr is not None:
                num_id_el = numpr.find(W + "numId")
                if num_id_el is not None:
                    direct_num_id = num_id_el.get(W + "val")
                ilvl_el = numpr.find(W + "ilvl")
                if ilvl_el is not None:
                    raw_ilvl = ilvl_el.get(W + "val")
                    if raw_ilvl is not None:
                        try:
                            direct_ilvl = int(raw_ilvl)
                        except ValueError:
                            direct_ilvl = None
        num_id = direct_num_id
        ilvl = direct_ilvl
        if num_id is None and style_id is not None:
            style_num_id, style_ilvl = self._resolved_styles.get(style_id, (None, None))
            if style_num_id is not None:
                num_id = style_num_id
                if ilvl is None:
                    ilvl = style_ilvl
        if not isinstance(num_id, str) or num_id == "0":
            return None
        level_index = ilvl if ilvl is not None and ilvl >= 0 else 0
        levels = self._levels_by_num.get(num_id)
        if levels is None:
            self._add_problem(f"Không tìm thấy định nghĩa đánh số cho numId {num_id}.")
            return None
        level = levels.get(level_index)
        if level is None:
            self._add_problem(
                f"Không tìm thấy định nghĩa đánh số cho numId {num_id} cấp {level_index + 1}."
            )
            return None
        key = (num_id, level_index)
        if key in self._counters:
            self._counters[key] += 1
        else:
            self._counters[key] = level.start
        for counter_key in list(self._counters):
            if counter_key[0] == num_id and counter_key[1] > level_index:
                del self._counters[counter_key]

        unsupported: list[str] = []
        if level.fmt not in _SUPPORTED_NUMBER_FORMATS:
            unsupported.append(level.fmt)

        def replace_token(match: re.Match[str]) -> str:
            referenced_index = int(match.group(1)) - 1
            referenced_level = levels.get(referenced_index)
            if referenced_level is None:
                unsupported.append(f"cấp {referenced_index + 1}")
                return match.group(0)
            if referenced_level.fmt not in _SUPPORTED_NUMBER_FORMATS:
                unsupported.append(referenced_level.fmt)
                return match.group(0)
            value = self._counters.get((num_id, referenced_index), referenced_level.start)
            return _format_numbering_value(value, referenced_level.fmt)

        label = _NUMBER_TOKEN_RE.sub(replace_token, level.template).strip()
        if unsupported:
            for fmt in dict.fromkeys(unsupported):
                self._add_problem(f"Không hỗ trợ định dạng đánh số tự động: {fmt}.")
            return None
        return label or None


def _paragraph_text(paragraph: Any, numbering: _DocxNumbering) -> str:
    collected: list[str] = []
    _collect_text(paragraph, collected)
    text = "".join(collected).strip()
    prefix = numbering.prefix_for(paragraph)
    if prefix and text:
        return f"{prefix} {text}"
    if prefix:
        return prefix
    return text


def _extract_table(table: Any, numbering: _DocxNumbering) -> list[str]:
    lines: list[str] = []
    for row in _iter_table_rows(table):
        cells: list[str] = []
        for cell in _iter_row_cells(row):
            if _is_vertical_merge_continuation(cell):
                continue
            cell_lines = _extract_container(cell, numbering)
            cells.append(" ".join(line.strip() for line in cell_lines if line.strip()))
        if any(cell for cell in cells):
            lines.append(" | ".join(cells))
    return lines


def _extract_container(container: Any, numbering: _DocxNumbering) -> list[str]:
    lines: list[str] = []
    for kind, element in _iter_blocks(container):
        if kind == "p":
            text = _paragraph_text(element, numbering)
            if text:
                lines.append(text)
        else:
            lines.extend(_extract_table(element, numbering))
    return lines


def _header_footer_lines(document: Any, numbering: _DocxNumbering) -> tuple[list[str], list[str]]:
    headers: list[str] = []
    footers: list[str] = []
    seen_parts: set[str] = set()
    try:
        relationships = list(document.part.rels.values())
    except AttributeError:
        return headers, footers
    for relationship in relationships:
        if getattr(relationship, "is_external", False):
            continue
        try:
            part = relationship.target_part
        except (AttributeError, KeyError, NotImplementedError):
            continue
        partname = str(getattr(part, "partname", ""))
        if not partname or partname in seen_parts:
            continue
        element = getattr(part, "element", None)
        if element is None:
            continue
        tag = getattr(element, "tag", None)
        if tag == W + "hdr":
            seen_parts.add(partname)
            headers.extend(_extract_container(element, numbering))
        elif tag == W + "ftr":
            seen_parts.add(partname)
            footers.extend(_extract_container(element, numbering))
    return headers, footers


def parse_docx(path: Path) -> ParsedDocument:
    document = Document(str(path))
    numbering = _DocxNumbering(document)
    headers, footers = _header_footer_lines(document, numbering)
    body_lines = _extract_container(document.element.body, numbering)
    lines = [*headers, *body_lines, *footers]
    return ParsedDocument(
        pages=[ParsedPage(page_number=1, text="\n".join(lines), needs_ocr=False)],
        problems=list(numbering.problems),
    )


def parse_document(path: Path, file_type: str) -> ParsedDocument:
    if file_type == "pdf":
        return parse_pdf(path)
    if file_type == "docx":
        return parse_docx(path)
    raise ValueError(f"Unsupported document file type: {file_type}")
