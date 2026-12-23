from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pymupdf
from docx import Document
from PIL import Image

from core.export import (
    ExportChart,
    ExportMessage,
    render_conversation_docx,
    render_conversation_pdf,
    render_table_xlsx,
)


def _chart_png() -> bytes:
    image = Image.new("RGB", (320, 180), (12, 102, 97))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _messages() -> list[ExportMessage]:
    return [
        ExportMessage(
            role="user",
            content="Thời hạn thanh toán là bao nhiêu ngày?",
        ),
        ExportMessage(
            role="assistant",
            content="Thời hạn thanh toán là 30 ngày [1].",
            citations=[
                {
                    "file_name": "hop_dong.pdf",
                    "page_number": 3,
                    "section": "Điều 2",
                    "text": "Bên mua thanh toán trong vòng 30 ngày.",
                }
            ],
            charts=[ExportChart(name="chart.png", content=_chart_png())],
        ),
    ]


def test_render_docx_contains_answers_citations_and_chart() -> None:
    data = render_conversation_docx(
        "Hợp đồng An Nhiên",
        datetime(2026, 12, 23, tzinfo=UTC),
        _messages(),
    )
    document = Document(BytesIO(data))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)

    assert "Hợp đồng An Nhiên" in text
    assert "Thời hạn thanh toán là bao nhiêu ngày?" in text
    assert "Thời hạn thanh toán là 30 ngày" in text
    assert "[1] hop_dong.pdf" in text
    assert "trang 3" in text
    assert "Điều 2" in text
    assert "Bên mua thanh toán trong vòng 30 ngày." in text
    assert len(document.inline_shapes) == 1


def test_render_pdf_contains_vietnamese_text_citations_and_chart() -> None:
    long_messages = _messages()
    long_messages.append(ExportMessage(role="assistant", content="Nội dung dài.\n" * 80))

    data = render_conversation_pdf(
        "Hợp đồng An Nhiên",
        datetime(2026, 12, 23, tzinfo=UTC),
        long_messages,
    )
    document: Any = pymupdf.open(stream=data, filetype="pdf")
    try:
        text = "\n".join(page.get_text() for page in document)
        images = sum(len(page.get_images(full=True)) for page in document)

        assert len(document) >= 2
        assert "Hợp đồng An Nhiên" in text
        assert "Thời hạn thanh toán là 30 ngày" in text
        assert "hop_dong.pdf" in text
        assert "Điều 2" in text
        assert images >= 1
    finally:
        document.close()


def test_render_table_xlsx_converts_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "expenses.csv"
    csv_path.write_text(
        "Ngày,Số tiền\n2026-01-01,1000\n2026-01-02,2000\n",
        encoding="utf-8",
    )

    data = render_table_xlsx(csv_path, "csv", "expenses_2026")
    sheets = pd.read_excel(BytesIO(data), sheet_name=None)

    assert list(sheets) == ["expenses_2026"]
    frame = sheets["expenses_2026"]
    assert list(frame.columns) == ["Ngày", "Số tiền"]
    assert [str(value) for value in frame["Ngày"].tolist()] == ["2026-01-01", "2026-01-02"]
    assert [str(value) for value in frame["Số tiền"].tolist()] == ["1000", "2000"]


def test_render_table_xlsx_preserves_multi_sheet_workbook(tmp_path: Path) -> None:
    source = tmp_path / "sales.xlsx"
    with pd.ExcelWriter(source, engine="openpyxl") as writer:
        pd.DataFrame({"Mã": ["SP1", "SP2"], "Số lượng": [3, 5]}).to_excel(
            writer, sheet_name="Bán hàng", index=False
        )
        pd.DataFrame({"Kho": ["Hà Nội"], "Tồn": [20]}).to_excel(
            writer, sheet_name="Tồn kho", index=False
        )

    data = render_table_xlsx(source, "xlsx", "sales_2026")
    sheets = pd.read_excel(BytesIO(data), sheet_name=None)

    assert list(sheets) == ["Bán hàng", "Tồn kho"]
    assert [str(value) for value in sheets["Bán hàng"]["Mã"].tolist()] == ["SP1", "SP2"]
    assert [str(value) for value in sheets["Tồn kho"]["Kho"].tolist()] == ["Hà Nội"]
