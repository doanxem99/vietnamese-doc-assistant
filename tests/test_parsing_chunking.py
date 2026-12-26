from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn

from core.ingestion.chunking import chunk_document
from core.ingestion.parsing import ParsedDocument, ParsedPage, parse_document, parse_docx, parse_pdf
from evals.data.generate_documents import generate_documents

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
NS = (
    f'xmlns:w="{W_NS}" '
    f'xmlns:mc="{MC_NS}" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
)


@pytest.fixture(scope="module")
def docs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("ingestion_documents")
    generate_documents(output_dir)
    return output_dir


def test_parse_pdf_extracts_text_and_tables_and_marks_scanned_pages(docs_dir: Path) -> None:
    contract = parse_pdf(docs_dir / "customer_contract_an_nhien.pdf")
    assert len(contract.pages) == 5
    assert "Hợp đồng nguyên tắc" in contract.pages[0].text
    assert not any(page.needs_ocr for page in contract.pages)

    price_list = parse_pdf(docs_dir / "price_list_2026.pdf")
    assert "HH-001" in price_list.pages[0].text
    assert "|" in price_list.pages[0].text

    invoice = parse_pdf(docs_dir / "invoice_HD-2026-001.pdf")
    assert len(invoice.pages) == 1
    assert invoice.pages[0].needs_ocr is True
    assert invoice.pages[0].text == ""


def test_parse_pdf_warns_about_legacy_old_fonts(tmp_path: Path) -> None:
    import pymupdf

    from core.ingestion.parsing import LEGACY_FONT_PROBLEM

    font_path = Path(__file__).resolve().parents[1] / "evals" / "data" / "fonts" / "DejaVuSans.ttf"
    path = tmp_path / "old-font.pdf"
    document = pymupdf.open()  # type: ignore[no-untyped-call]
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Old font sample",
        fontname=".VnTime",
        fontfile=str(font_path),
    )
    document.save(path)  # type: ignore[no-untyped-call]
    document.close()  # type: ignore[no-untyped-call]

    parsed = parse_pdf(path)

    assert parsed.pages[0].text == "Old font sample"
    assert LEGACY_FONT_PROBLEM in parsed.problems


def _add_numbering(
    document: Any,
    *,
    abstract_id: int,
    num_id: int,
    fmt: str,
    template: str,
) -> None:
    numbering = document.part.numbering_part.element
    numbering.append(
        parse_xml(
            f'<w:abstractNum {NS} w:abstractNumId="{abstract_id}">'
            f'<w:lvl w:ilvl="0"><w:start w:val="1"/>'
            f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val="{template}"/>'
            "</w:lvl></w:abstractNum>"
        )
    )
    numbering.append(
        parse_xml(
            f'<w:num {NS} w:numId="{num_id}"><w:abstractNumId w:val="{abstract_id}"/></w:num>'
        )
    )


def _add_numbered_paragraph(
    document: Any,
    text: str,
    *,
    num_id: int,
    ilvl: int = 0,
) -> None:
    paragraph = document.add_paragraph()
    properties = paragraph._p.get_or_add_pPr()
    num_pr = OxmlElement("w:numPr")
    ilvl_element = OxmlElement("w:ilvl")
    ilvl_element.set(qn("w:val"), str(ilvl))
    num_id_element = OxmlElement("w:numId")
    num_id_element.set(qn("w:val"), str(num_id))
    num_pr.append(ilvl_element)
    num_pr.append(num_id_element)
    properties.append(num_pr)
    paragraph.add_run(text)


def _build_complex_docx(path: Path) -> None:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "ĐẦU TRANG DUY NHẤT"
    document.sections[0].footer.paragraphs[0].text = "CUỐI TRANG DUY NHẤT"
    document.add_section()

    document.add_paragraph("Mở đầu hợp đồng.")
    tracked = document.add_paragraph()
    tracked._p.append(
        parse_xml(f'<w:r {NS}><w:t xml:space="preserve">Phạt vi phạm là </w:t></w:r>')
    )
    tracked._p.append(
        parse_xml(
            f'<w:ins {NS} w:id="1" w:author="A" w:date="2026-01-01T00:00:00Z">'
            "<w:r><w:t>8% giá trị hợp đồng</w:t></w:r></w:ins>"
        )
    )
    tracked._p.append(
        parse_xml(
            f'<w:del {NS} w:id="2" w:author="A" w:date="2026-01-01T00:00:00Z">'
            "<w:r><w:delText>khoản đã xóa</w:delText></w:r></w:del>"
        )
    )
    tracked._p.append(
        parse_xml(
            f'<w:moveFrom {NS} w:id="3" w:author="A" w:date="2026-01-01T00:00:00Z">'
            "<w:r><w:t>KHÔNG ĐƯỢC LẤY</w:t></w:r></w:moveFrom>"
        )
    )
    textbox = document.add_paragraph()
    textbox._p.append(
        parse_xml(
            f"<w:r {NS}><mc:AlternateContent>"
            '<mc:Choice Requires="wps"><w:drawing><wps:txbx><w:txbxContent>'
            "<w:p><w:r><w:t>NỘI DUNG HỘP VĂN BẢN</w:t></w:r></w:p>"
            "</w:txbxContent></wps:txbx></w:drawing></mc:Choice>"
            "<mc:Fallback><w:pict><w:txbxContent>"
            "<w:p><w:r><w:t>NỘI DUNG HỘP VĂN BẢN</w:t></w:r></w:p>"
            "</w:txbxContent></w:pict></mc:Fallback>"
            "</mc:AlternateContent></w:r>"
        )
    )

    horizontal = document.add_table(rows=1, cols=2)
    merged = horizontal.cell(0, 0).merge(horizontal.cell(0, 1))
    merged.text = "Ô GỘP NGANG"
    horizontal.cell(0, 0).add_paragraph("NỘI DUNG SAU GỘP")

    vertical = document.add_table(rows=2, cols=1)
    merged_vertical = vertical.cell(0, 0).merge(vertical.cell(1, 0))
    merged_vertical.text = "Ô GỘP DỌC"

    outer = document.add_table(rows=1, cols=1)
    outer_cell = outer.cell(0, 0)
    outer_cell.text = "Ô NGOÀI"
    nested = outer_cell.add_table(rows=1, cols=2)
    nested.cell(0, 0).text = "TRONG 1"
    nested.cell(0, 1).text = "TRONG 2"

    _add_numbering(
        document,
        abstract_id=90,
        num_id=90,
        fmt="decimal",
        template="Điều %1",
    )
    for index in range(5):
        _add_numbered_paragraph(
            document,
            f"Điều khoản số {index + 1}",
            num_id=90,
        )
    _add_numbering(
        document,
        abstract_id=91,
        num_id=91,
        fmt="lowerLetter",
        template="Mục %1",
    )
    for index in range(2):
        _add_numbered_paragraph(
            document,
            f"Mục nội dung {index + 1}",
            num_id=91,
        )
    _add_numbering(
        document,
        abstract_id=92,
        num_id=92,
        fmt="upperRoman",
        template="Chương %1",
    )
    for index in range(2):
        _add_numbered_paragraph(
            document,
            f"Chương nội dung {index + 1}",
            num_id=92,
        )
    _add_numbering(
        document,
        abstract_id=93,
        num_id=93,
        fmt="bullet",
        template="•",
    )
    _add_numbered_paragraph(document, "Dòng gạch đầu dòng", num_id=93)
    document.add_paragraph("Kết thúc hợp đồng.")
    document.save(str(path))


def test_parse_docx_extracts_paragraphs_and_tables(docs_dir: Path) -> None:
    document = parse_docx(docs_dir / "supplier_contract_viet_xanh.docx")

    assert len(document.pages) == 1
    text = document.pages[0].text
    assert "Số lượng đặt hàng tối thiểu" in text
    assert "50 đơn vị" in text
    assert "31/12/2026" in text
    assert "|" in text
    assert document.pages[0].needs_ocr is False


def test_parse_docx_collects_tracked_text_boxes_nested_tables_headers_and_numbers(
    tmp_path: Path,
) -> None:
    path = tmp_path / "complex.docx"
    _build_complex_docx(path)

    parsed = parse_docx(path)
    text = parsed.pages[0].text

    assert text.count("ĐẦU TRANG DUY NHẤT") == 1
    assert text.count("CUỐI TRANG DUY NHẤT") == 1
    assert "Phạt vi phạm là 8% giá trị hợp đồng" in text
    assert "khoản đã xóa" in text
    assert "KHÔNG ĐƯỢC LẤY" not in text
    assert text.count("NỘI DUNG HỘP VĂN BẢN") == 1
    assert text.count("Ô GỘP NGANG") == 1
    assert "NỘI DUNG SAU GỘP" in text
    assert text.count("Ô GỘP DỌC") == 1
    assert text.count("Ô NGOÀI") == 1
    assert "TRONG 1 | TRONG 2" in text
    assert "Điều 5 Điều khoản số 5" in text
    assert "Mục a Mục nội dung 1" in text
    assert "Mục b Mục nội dung 2" in text
    assert "Chương I Chương nội dung 1" in text
    assert "Chương II Chương nội dung 2" in text
    assert "Dòng gạch đầu dòng" in text
    assert any("bullet" in problem for problem in parsed.problems)
    assert "KHÔNG ĐƯỢC LẤY" not in text
    assert "NỘI DUNG HỘP VĂN BẢN" in text

    assert text.index("ĐẦU TRANG DUY NHẤT") < text.index("Mở đầu hợp đồng.")
    assert text.index("Kết thúc hợp đồng.") < text.index("CUỐI TRANG DUY NHẤT")
    assert text.index("Phạt vi phạm là 8% giá trị hợp đồng") < text.index("NỘI DUNG HỘP VĂN BẢN")
    assert text.index("NỘI DUNG HỘP VĂN BẢN") < text.index("Ô GỘP NGANG")
    assert text.index("Ô NGOÀI TRONG 1 | TRONG 2") < text.index("Điều 1 Điều khoản số 1")


def test_parse_document_dispatches_by_type(docs_dir: Path) -> None:
    assert parse_document(docs_dir / "internal_policy.pdf", "pdf").pages
    with pytest.raises(ValueError):
        parse_document(docs_dir / "internal_policy.pdf", "txt")


def test_chunk_document_preserves_page_numbers_sections_and_original_text(
    docs_dir: Path,
) -> None:
    chunks = chunk_document(parse_pdf(docs_dir / "customer_contract_an_nhien.pdf"))

    assert chunks
    assert all(chunk.page_number is not None for chunk in chunks)
    assert any(
        chunk.page_number == 2 and chunk.section and "Điều 2" in chunk.section for chunk in chunks
    )
    assert any(
        chunk.page_number == 3 and chunk.section and "Điều 3" in chunk.section for chunk in chunks
    )
    all_text = "\n".join(chunk.content for chunk in chunks)
    assert "05/01/2026" in all_text
    assert "2026-01-05" not in all_text
    assert "100.000.000" in all_text
    assert "100000000" not in all_text
    assert any("\n" in chunk.content for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_chunk_document_requires_number_or_roman_for_phan_muc_chuong_headings() -> None:
    document = ParsedDocument(
        pages=[
            ParsedPage(
                page_number=1,
                text=(
                    "Phần trăm trên tổng đơn hàng.\n"
                    "Mục đích sử dụng sản phẩm.\n"
                    "Chương trình khuyến mãi.\n"
                    "Phần 1. Quy định chung\n"
                    "Nội dung phần một.\n"
                    "Mục 2. Thanh toán\n"
                    "Nội dung mục hai.\n"
                    "Chương IV. Điều khoản chung\n"
                    "Nội dung chương bốn."
                ),
                needs_ocr=False,
            )
        ]
    )

    chunks = chunk_document(document)

    sections = [chunk.section for chunk in chunks]
    assert sections == [
        None,
        "Phần 1. Quy định chung",
        "Mục 2. Thanh toán",
        "Chương IV. Điều khoản chung",
    ]
    all_text = "\n".join(chunk.content for chunk in chunks)
    assert "Phần trăm trên tổng đơn hàng." in all_text
    assert "Mục đích sử dụng sản phẩm." in all_text
    assert "Chương trình khuyến mãi." in all_text


def test_chunk_document_marks_scanned_pages_needs_ocr(docs_dir: Path) -> None:
    chunks = chunk_document(parse_pdf(docs_dir / "invoice_HD-2026-001.pdf"))

    assert len(chunks) == 1
    assert chunks[0].needs_ocr is True
    assert chunks[0].page_number == 1
    assert chunks[0].content == ""
    assert chunks[0].chunk_index == 0


def test_chunk_document_splits_long_sections() -> None:
    document = ParsedDocument(
        pages=[
            ParsedPage(
                page_number=1,
                text="Điều 1. Nội dung dài\n" + "nội dung " * 500,
                needs_ocr=False,
            )
        ]
    )

    chunks = chunk_document(document)

    assert len(chunks) > 1
    assert all(chunk.page_number == 1 for chunk in chunks)
    assert all(chunk.section == "Điều 1. Nội dung dài" for chunk in chunks)
    assert all(len(chunk.content) <= 1200 for chunk in chunks)
