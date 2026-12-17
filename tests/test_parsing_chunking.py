from pathlib import Path

import pytest

from core.ingestion.chunking import chunk_document
from core.ingestion.parsing import ParsedDocument, ParsedPage, parse_document, parse_docx, parse_pdf
from evals.data.generate_documents import generate_documents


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


def test_parse_docx_extracts_paragraphs_and_tables(docs_dir: Path) -> None:
    document = parse_docx(docs_dir / "supplier_contract_viet_xanh.docx")

    assert len(document.pages) == 1
    text = document.pages[0].text
    assert "Số lượng đặt hàng tối thiểu" in text
    assert "50 đơn vị" in text
    assert "31/12/2026" in text
    assert "|" in text
    assert document.pages[0].needs_ocr is False


def test_parse_document_dispatches_by_type(docs_dir: Path) -> None:
    assert parse_document(docs_dir / "internal_policy.pdf", "pdf").pages
    with pytest.raises(ValueError):
        parse_document(docs_dir / "internal_policy.pdf", "txt")


def test_chunk_document_preserves_page_numbers_sections_and_normalizes(docs_dir: Path) -> None:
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
    assert "2026-01-05" in all_text
    assert "05/01/2026" not in all_text
    assert "100000000" in all_text
    assert "100.000.000" not in all_text
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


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
