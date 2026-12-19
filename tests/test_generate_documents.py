from pathlib import Path

import pymupdf
import pytest
from docx import Document

from evals.data.catalog import CUSTOMERS, INVOICES, PRODUCTS
from evals.data.generate_documents import generate_documents


@pytest.fixture(scope="module")
def generated_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("synthetic_documents")
    generate_documents(output_dir)
    return output_dir


def test_generates_expected_document_files(generated_dir: Path) -> None:
    expected = {
        "customer_contract_an_nhien.pdf",
        "customer_contract_binh_minh.pdf",
        "customer_contract_hong_phuc.pdf",
        "supplier_contract_viet_xanh.docx",
        "price_list_2026.pdf",
        "internal_policy.pdf",
        "invoice_HD-2026-001.pdf",
        "invoice_HD-2026-002.pdf",
        "invoice_HD-2026-003.pdf",
        "invoice_HD-2026-004.pdf",
        "invoice_HD-2026-005.pdf",
    }

    actual = {path.name for path in generated_dir.iterdir() if path.is_file()}

    assert actual == expected
    assert all((generated_dir / name).stat().st_size > 0 for name in expected)


def test_customer_contracts_have_required_pages_terms_and_synthetic_label(
    generated_dir: Path,
) -> None:
    for filename, customer in [
        ("customer_contract_an_nhien.pdf", CUSTOMERS[0]),
        ("customer_contract_binh_minh.pdf", CUSTOMERS[1]),
        ("customer_contract_hong_phuc.pdf", CUSTOMERS[2]),
    ]:
        with pymupdf.open(generated_dir / filename) as document:
            assert 4 <= document.page_count <= 8
            text = "\n".join(page.get_text() for page in document)

        assert "Hợp đồng nguyên tắc phân phối hàng hóa" in text
        assert customer.name in text
        assert "chiết khấu" in text.lower()
        assert "thanh toán" in text.lower()
        assert "giao hàng" in text.lower()
        assert "phạt" in text.lower()
        assert f"{customer.payment_term_days} ngày" in text
        assert "synthetic" in text.lower()


def test_catalog_has_eighty_unique_products() -> None:
    codes = [product.code for product in PRODUCTS]

    assert len(PRODUCTS) == 80
    assert codes == [f"HH-{index:03d}" for index in range(1, 81)]
    assert len({product.name for product in PRODUCTS}) == 80
    assert all(product.price_vnd > 0 for product in PRODUCTS)
    assert all(product.unit for product in PRODUCTS)


def test_price_list_pdf_contains_all_products_and_tables(generated_dir: Path) -> None:
    with pymupdf.open(generated_dir / "price_list_2026.pdf") as document:
        assert document.page_count >= 4
        text = "\n".join(page.get_text() for page in document)
        assert all(page.get_drawings() for page in document)

    for product in PRODUCTS:
        assert product.code in text
        assert product.name in text
    assert "80 sản phẩm" in text
    assert "synthetic" in text.lower()


def test_supplier_contract_docx_contains_moq_and_price_validity(
    generated_dir: Path,
) -> None:
    document = Document(str(generated_dir / "supplier_contract_viet_xanh.docx"))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    text = "\n".join(parts)

    assert "Công ty TNHH Sản xuất Nhựa Việt Xanh" in text
    assert "Số lượng đặt hàng tối thiểu" in text
    assert "50 đơn vị" in text
    assert "Hiệu lực giá" in text
    assert "01/01/2026" in text
    assert "31/12/2026" in text
    assert "synthetic" in text.lower()


def test_internal_policy_pdf_contains_required_sections(generated_dir: Path) -> None:
    with pymupdf.open(generated_dir / "internal_policy.pdf") as document:
        text = "\n".join(page.get_text() for page in document)

    assert "Chính sách nội bộ" in text
    assert "đổi trả" in text.lower()
    assert "phê duyệt chi phí" in text.lower()
    assert "nghỉ phép" in text.lower()
    assert "synthetic" in text.lower()


def test_invoices_are_image_only_pdfs(generated_dir: Path) -> None:
    assert len(INVOICES) == 5
    for invoice in INVOICES:
        path = generated_dir / f"invoice_{invoice.number}.pdf"
        with pymupdf.open(path) as document:
            assert document.page_count == 1
            page = document[0]
            assert page.get_text().strip() == ""
            images = page.get_images(full=True)
            assert len(images) == 1
            assert images[0][2] > 100
            assert images[0][3] > 100
        raw_pdf = path.read_bytes()
        assert b"/Im0 " in raw_pdf
        assert b"fzImg-" not in raw_pdf


def test_generation_is_byte_reproducible(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"

    generate_documents(first)
    generate_documents(second)

    for path in sorted(first.iterdir()):
        assert path.read_bytes() == (second / path.name).read_bytes(), path.name
