from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pymupdf
from docx import Document
from docx.document import Document as DocxDocument

from evals.data.archive import normalize_office_zip
from evals.data.catalog import (
    COMPANY_ADDRESS,
    COMPANY_EMAIL,
    COMPANY_NAME,
    COMPANY_PHONE,
    COMPANY_REPRESENTATIVE,
    COMPANY_REPRESENTATIVE_TITLE,
    COMPANY_TAX_CODE,
    CUSTOMERS,
    INVOICES,
    PRODUCTS,
    SUPPLIER,
    Customer,
    DiscountTier,
    Invoice,
)

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
MARGIN = 56.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
FONT_DIR = Path(__file__).resolve().parent / "fonts"
FONT_REGULAR = FONT_DIR / "DejaVuSans.ttf"
FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"
SYNTHETIC_LABEL = "TÀI LIỆU TỔNG HỢP (SYNTHETIC) - KHÔNG PHẢI DỮ LIỆU THẬT"
FIXED_TIMESTAMP = datetime(2026, 1, 5, 8, 0, 0)
CONTRACT_PAGE_DISCOUNT = 2
CONTRACT_PAGE_PAYMENT = 3
CONTRACT_PAGE_DELIVERY = 3
CONTRACT_PAGE_PENALTY = 4
POLICY_PAGE_RETURNS = 1
POLICY_PAGE_EXPENSE_APPROVAL = 2
POLICY_PAGE_LEAVE = 3
PDF_METADATA = {
    "title": "Synthetic Vietnamese business document",
    "author": "Synthetic Data Generator",
    "subject": "Synthetic data for the Vietnamese document assistant",
    "creator": "evals/data/generate_documents.py",
    "producer": "PyMuPDF",
    "creationDate": "D:20260105080000Z",
    "modDate": "D:20260105080000Z",
}


def format_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def format_percent(value: float) -> str:
    return f"{value:g}%".replace(".", ",")


def _tier_label(tier: DiscountTier) -> str:
    if tier.max_amount_vnd is None:
        return f"Trên {format_vnd(tier.min_amount_vnd - 1)} đồng"
    if tier.min_amount_vnd == 0:
        return f"Đến {format_vnd(tier.max_amount_vnd)} đồng"
    return f"Từ {format_vnd(tier.min_amount_vnd)} đến {format_vnd(tier.max_amount_vnd)} đồng"


def _font_path(bold: bool) -> str:
    return str(FONT_BOLD if bold else FONT_REGULAR)


def _insert_text(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text: str,
    *,
    fontsize: float = 11.0,
    bold: bool = False,
    color: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    result = page.insert_textbox(
        rect,
        text,
        fontname="dejavu-bold" if bold else "dejavu",
        fontfile=_font_path(bold),
        fontsize=fontsize,
        lineheight=1.35,
        color=color,
    )
    if result < 0:
        raise ValueError(f"Text does not fit in rectangle {rect}: {text[:60]!r}")


def _add_page_chrome(
    page: pymupdf.Page,
    *,
    title: str,
    page_number: int,
    total_pages: int,
) -> None:
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 24, PAGE_WIDTH - MARGIN, 40),
        SYNTHETIC_LABEL,
        fontsize=7.5,
        bold=True,
        color=(0.55, 0.1, 0.1),
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 42, PAGE_WIDTH - MARGIN, 68),
        title,
        fontsize=14,
        bold=True,
    )
    page.draw_line(
        pymupdf.Point(MARGIN, 74),
        pymupdf.Point(PAGE_WIDTH - MARGIN, 74),
        color=(0.2, 0.2, 0.2),
        width=0.8,
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 808, PAGE_WIDTH - MARGIN, 826),
        f"{COMPANY_NAME} - Trang {page_number}/{total_pages}",
        fontsize=7.5,
        color=(0.4, 0.4, 0.4),
    )


def _draw_table(
    page: pymupdf.Page,
    *,
    top: float,
    col_widths: tuple[float, ...],
    rows: Sequence[Sequence[str]],
    fontsize: float = 8.5,
    row_height: float = 24.0,
) -> float:
    y = top
    for row_index, row in enumerate(rows):
        x = MARGIN
        for cell, width in zip(row, col_widths, strict=True):
            rect = pymupdf.Rect(x, y, x + width, y + row_height)
            page.draw_rect(rect, color=(0.35, 0.35, 0.35), width=0.5)
            _insert_text(
                page,
                pymupdf.Rect(x + 4, y + 4, x + width - 4, y + row_height - 3),
                cell,
                fontsize=fontsize,
                bold=row_index == 0,
            )
            x += width
        y += row_height
    return y


def _save_pdf(document: pymupdf.Document, path: Path) -> None:
    document.set_metadata(PDF_METADATA)
    document.save(
        path,
        garbage=3,
        deflate=True,
        no_new_id=True,
        reproducible=True,
    )
    document.close()


def _contract_pages(customer: Customer, index: int) -> list[str]:
    contract_number = f"HĐPP-2026-{index:02d}"
    tier_rows = "\n".join(
        f"- {_tier_label(tier)}: {format_percent(tier.discount_percent)}"
        for tier in customer.discount_tiers
    )
    return [
        (
            "Hợp đồng nguyên tắc phân phối hàng hóa\n"
            f"Số: {contract_number}\n"
            "Ngày lập: 05/01/2026\n\n"
            f"BÊN A (BÊN BÁN): {COMPANY_NAME}\n"
            f"Địa chỉ: {COMPANY_ADDRESS}\n"
            f"Mã số thuế: {COMPANY_TAX_CODE}\n"
            f"Điện thoại: {COMPANY_PHONE} - Email: {COMPANY_EMAIL}\n"
            f"Người đại diện: {COMPANY_REPRESENTATIVE} - {COMPANY_REPRESENTATIVE_TITLE}\n\n"
            f"BÊN B (BÊN MUA): {customer.name}\n"
            f"Địa chỉ: {customer.address}\n"
            f"Mã số thuế: {customer.tax_code}\n"
            f"Người đại diện: {customer.contact_person}\n\n"
            "Căn cứ nhu cầu hợp tác phân phối hàng hóa gia dụng, hai bên thống nhất "
            "ký Hợp đồng nguyên tắc này với các điều khoản sau đây."
        ),
        (
            "Điều 1. Phạm vi hợp đồng và sản phẩm\n"
            "Bên A cung cấp cho Bên B các sản phẩm hàng gia dụng theo danh mục và "
            "bảng giá được hai bên xác nhận trong từng đơn hàng. Sản phẩm được giao "
            "đúng mã hàng, quy cách và chất lượng theo tiêu chuẩn công bố.\n\n"
            "Điều 2. Chiết khấu theo doanh số\n"
            "Mức chiết khấu áp dụng theo tổng doanh số thanh toán trong tháng của "
            "Bên B như sau:\n"
            f"{tier_rows}\n\n"
            "Chiết khấu được ghi nhận vào kỳ thanh toán kế tiếp sau khi đối chiếu "
            "công nợ. Các khoản điều chỉnh, trả hàng và giảm giá khác được trừ trước "
            "khi xác định doanh số tính chiết khấu."
        ),
        (
            f"Điều 3. Thời hạn thanh toán\n"
            f"Bên B thanh toán cho Bên A trong thời hạn {customer.payment_term_days} ngày "
            "kể từ ngày nhận hàng và nhận đủ hóa đơn giá trị gia tăng hợp lệ. "
            "Phương thức thanh toán: chuyển khoản vào tài khoản của Bên A. "
            "Mọi khoản thanh toán được ghi nhận theo ngày tiền về tài khoản.\n\n"
            "Điều 4. Giao hàng\n"
            f"{customer.delivery_term} Địa điểm giao hàng là kho của Bên B tại địa chỉ "
            f"{customer.address}, trừ khi hai bên thỏa thuận khác bằng văn bản. "
            "Bên B kiểm tra số lượng, mã hàng và tình trạng hàng hóa khi nhận hàng; "
            "mọi thiếu hụt hoặc hư hỏng phải được ghi nhận trong biên bản giao nhận."
        ),
        (
            "Điều 5. Phạt vi phạm và bồi thường\n"
            f"Trường hợp chậm thanh toán, Bên B chịu mức phạt {customer.penalty_rate} "
            "trên số tiền chậm thanh toán cho mỗi ngày chậm, nhưng tổng mức phạt không "
            "vượt quá 8% giá trị hóa đơn chậm thanh toán. Trường hợp giao hàng chậm do "
            "lỗi của Bên A, Bên A chịu mức phạt tương tự trên giá trị đơn hàng bị chậm.\n\n"
            "Điều 6. Bảo mật và chấm dứt hợp đồng\n"
            "Hai bên bảo mật thông tin kinh doanh, giá cả và dữ liệu khách hàng. "
            "Một bên có quyền chấm dứt hợp đồng trước thời hạn nếu bên kia vi phạm "
            "nghĩa vụ thanh toán hoặc nghĩa vụ giao hàng nghiêm trọng và không khắc "
            "phục trong vòng 15 ngày kể từ ngày nhận thông báo."
        ),
        (
            "Điều 7. Điều khoản chung\n"
            "Hợp đồng có hiệu lực từ ngày 01/01/2026 đến hết ngày 31/12/2026. "
            "Các đơn hàng phát sinh trong thời hạn hợp đồng tiếp tục được thực hiện "
            "theo các điều khoản của hợp đồng này cho đến khi hoàn tất. "
            "Hợp đồng được lập thành 02 bản, mỗi bên giữ 01 bản có giá trị pháp lý "
            "như nhau. Mọi tranh chấp được giải quyết thương lượng trước; nếu không "
            "thành, hai bên đưa ra Tòa án có thẩm quyền tại thành phố Đà Nẵng.\n\n"
            "ĐẠI DIỆN BÊN A\n"
            f"{COMPANY_REPRESENTATIVE}\n"
            f"{COMPANY_REPRESENTATIVE_TITLE}\n\n"
            "ĐẠI DIỆN BÊN B\n"
            f"{customer.contact_person}\n"
            f"{customer.name}"
        ),
    ]


def _generate_customer_contract(customer: Customer, index: int, output_dir: Path) -> Path:
    pages = _contract_pages(customer, index)
    document = pymupdf.open()
    title = "Hợp đồng nguyên tắc phân phối hàng hóa"
    for page_index, page_text in enumerate(pages, start=1):
        page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        _add_page_chrome(
            page,
            title=title,
            page_number=page_index,
            total_pages=len(pages),
        )
        if page_index == 2:
            heading, rest = page_text.split("\n", 1)
            body, discount_intro = rest.split("Điều 2. Chiết khấu theo doanh số", 1)
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 92, PAGE_WIDTH - MARGIN, 180),
                f"{heading}\n{body.strip()}",
                fontsize=10.5,
            )
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 190, PAGE_WIDTH - MARGIN, 250),
                "Điều 2. Chiết khấu theo doanh số"
                + discount_intro.split("như sau:", 1)[0]
                + "như sau:",
                fontsize=10.5,
                bold=False,
            )
            rows = [("Doanh số thanh toán trong tháng", "Chiết khấu")]
            rows.extend(
                (_tier_label(tier), format_percent(tier.discount_percent))
                for tier in customer.discount_tiers
            )
            bottom = _draw_table(
                page,
                top=258,
                col_widths=(360.0, 123.0),
                rows=rows,
                fontsize=9.5,
                row_height=26,
            )
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, bottom + 16, PAGE_WIDTH - MARGIN, 780),
                "Chiết khấu được ghi nhận vào kỳ thanh toán kế tiếp sau khi đối chiếu "
                "công nợ. Các khoản điều chỉnh, trả hàng và giảm giá khác được trừ "
                "trước khi xác định doanh số tính chiết khấu.",
                fontsize=10.5,
            )
        else:
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 92, PAGE_WIDTH - MARGIN, 780),
                page_text,
                fontsize=11,
            )

    path = output_dir / f"customer_contract_{customer.key}.pdf"
    _save_pdf(document, path)
    return path


def _generate_price_list(output_dir: Path) -> Path:
    document = pymupdf.open()
    page_size = 20
    total_pages = (len(PRODUCTS) + page_size - 1) // page_size
    title = "Bảng giá sản phẩm năm 2026"
    for page_index in range(total_pages):
        page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        _add_page_chrome(
            page,
            title=title,
            page_number=page_index + 1,
            total_pages=total_pages,
        )
        products = PRODUCTS[page_index * page_size : (page_index + 1) * page_size]
        if page_index == 0:
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 88, PAGE_WIDTH - MARGIN, 126),
                "Bảng giá gồm 80 sản phẩm hàng gia dụng. Giá bán lẻ đề xuất đã bao gồm "
                "thuế giá trị gia tăng. Đơn vị tính và mã hàng được ghi rõ cho từng sản phẩm.",
                fontsize=9.5,
            )
            table_top = 136.0
        else:
            table_top = 96.0
        rows: list[tuple[str, ...]] = [
            ("STT", "Mã hàng", "Tên sản phẩm", "Đơn vị", "Đơn giá (VND)")
        ]
        for offset, product in enumerate(products):
            rows.append(
                (
                    str(page_index * page_size + offset + 1),
                    product.code,
                    product.name,
                    product.unit,
                    format_vnd(product.price_vnd),
                )
            )
        bottom = _draw_table(
            page,
            top=table_top,
            col_widths=(34.0, 66.0, 224.0, 55.0, 104.0),
            rows=rows,
            fontsize=8.2,
            row_height=24.0,
        )
        if page_index == total_pages - 1:
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, bottom + 14, PAGE_WIDTH - MARGIN, 780),
                "Ghi chú: Bảng giá có hiệu lực từ ngày 01/01/2026. "
                "Giá có thể thay đổi theo chính sách nhà cung cấp và được thông báo trước.",
                fontsize=9,
            )
    path = output_dir / "price_list_2026.pdf"
    _save_pdf(document, path)
    return path


def _generate_policy(output_dir: Path) -> Path:
    document = pymupdf.open()
    pages = [
        (
            "Điều 1. Chính sách đổi trả hàng\n"
            "Khách hàng được đổi trả hàng trong vòng 7 ngày kể từ ngày nhận hàng nếu "
            "sản phẩm còn nguyên tem, nhãn, chưa qua sử dụng và có hóa đơn mua hàng. "
            "Hàng lỗi do nhà sản xuất được đổi mới hoặc hoàn tiền theo xác nhận của "
            "bộ phận kinh doanh. Chi phí vận chuyển đổi trả do lỗi sản phẩm được công ty "
            "chi trả; các trường hợp đổi trả khác do khách hàng chi trả.\n\n"
            "Quy trình tiếp nhận: nhân viên bán hàng kiểm tra tình trạng hàng, lập "
            "phiếu đổi trả và chuyển bộ phận kho xác nhận trong vòng 2 ngày làm việc. "
            "Hàng đổi trả được nhập lại kho sau khi kiểm định."
        ),
        (
            "Điều 2. Phê duyệt chi phí\n"
            "Mọi khoản chi phí phát sinh phải có chứng từ hợp lệ và được phê duyệt "
            "theo thẩm quyền trước khi thanh toán. Các mức phê duyệt như sau:\n\n"
            "Ngân sách tiếp khách, văn phòng phẩm và chi phí vận chuyển nội thành "
            "được tổng hợp theo tháng. Khoản chi vượt hạn mức phải trình bổ sung "
            "trước ngày 25 hằng tháng."
        ),
        (
            "Điều 3. Nghỉ phép\n"
            "Nhân viên chính thức có 12 ngày nghỉ phép năm. Nhân viên có thâm niên từ "
            "5 năm được cộng thêm 1 ngày cho mỗi năm làm việc tiếp theo. Đơn xin nghỉ "
            "phép phải được gửi trước ít nhất 3 ngày làm việc và được trưởng bộ phận "
            "phê duyệt.\n\n"
            "Nghỉ ốm đột xuất phải thông báo cho quản lý trực tiếp trong ngày đầu tiên "
            "và bổ sung giấy tờ y tế trong vòng 3 ngày làm việc. Nhân viên chưa sử dụng "
            "hết phép năm có thể chuyển tối đa 5 ngày sang quý đầu năm sau.\n\n"
            "Điều 4. Hiệu lực thi hành\n"
            "Chính sách này có hiệu lực từ ngày 01/01/2026 và được áp dụng cho toàn bộ "
            "nhân viên công ty. Bộ phận hành chính nhân sự chịu trách nhiệm giải thích "
            "và cập nhật chính sách khi có thay đổi."
        ),
    ]
    for page_index, text in enumerate(pages, start=1):
        page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        _add_page_chrome(
            page,
            title="Chính sách nội bộ",
            page_number=page_index,
            total_pages=len(pages),
        )
        if page_index == 2:
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 92, PAGE_WIDTH - MARGIN, 260),
                text.split("Các mức phê duyệt như sau:", 1)[0] + "Các mức phê duyệt như sau:",
                fontsize=10.5,
            )
            rows = [
                ("Mức chi phí", "Người phê duyệt"),
                ("Dưới 500.000 đồng", "Nhân viên tự phê duyệt"),
                ("Từ 500.000 đến 5.000.000 đồng", "Trưởng nhóm phê duyệt"),
                ("Trên 5.000.000 đến 20.000.000 đồng", "Giám đốc phê duyệt"),
                ("Trên 20.000.000 đồng", "Giám đốc và kế toán trưởng phê duyệt"),
            ]
            bottom = _draw_table(
                page,
                top=270,
                col_widths=(240.0, 243.0),
                rows=rows,
                fontsize=9.5,
                row_height=26,
            )
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, bottom + 16, PAGE_WIDTH - MARGIN, 780),
                text.split("Các mức phê duyệt như sau:", 1)[1].strip(),
                fontsize=10.5,
            )
        else:
            _insert_text(
                page,
                pymupdf.Rect(MARGIN, 92, PAGE_WIDTH - MARGIN, 780),
                text,
                fontsize=11,
            )
    path = output_dir / "internal_policy.pdf"
    _save_pdf(document, path)
    return path


def _generate_supplier_contract(output_dir: Path) -> Path:
    document: DocxDocument = Document()
    document.core_properties.title = "Hợp đồng cung cấp hàng hóa"
    document.core_properties.author = "Synthetic Data Generator"
    document.core_properties.last_modified_by = "Synthetic Data Generator"
    document.core_properties.created = FIXED_TIMESTAMP
    document.core_properties.modified = FIXED_TIMESTAMP
    document.core_properties.revision = 1

    document.add_heading("Hợp đồng cung cấp hàng hóa", level=1)
    document.add_paragraph(SYNTHETIC_LABEL)
    document.add_paragraph(
        f"Bên mua: {COMPANY_NAME}, địa chỉ {COMPANY_ADDRESS}, mã số thuế {COMPANY_TAX_CODE}."
    )
    document.add_paragraph(
        f"Bên bán: {SUPPLIER.name}, địa chỉ {SUPPLIER.address}, "
        f"mã số thuế {SUPPLIER.tax_code}, người đại diện {SUPPLIER.contact_person}."
    )
    document.add_heading("Điều khoản thương mại", level=2)

    table = document.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    header_cells = table.rows[0].cells
    header_cells[0].text = "Nội dung"
    header_cells[1].text = "Điều khoản"
    rows = [
        (
            "Số lượng đặt hàng tối thiểu",
            f"{SUPPLIER.min_order_quantity} đơn vị cho mỗi mã sản phẩm.",
        ),
        (
            "Số lượng tối thiểu đối với sản phẩm cồng kềnh",
            f"{SUPPLIER.bulky_min_order_quantity} đơn vị cho mỗi mã sản phẩm.",
        ),
        (
            "Hiệu lực giá",
            f"Từ ngày {SUPPLIER.price_valid_from} đến ngày {SUPPLIER.price_valid_to}.",
        ),
        (
            "Tần suất xem xét điều chỉnh giá",
            f"Xem xét {SUPPLIER.review_frequency}.",
        ),
    ]
    for label, value in rows:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value

    document.add_paragraph(
        "Hai bên thống nhất thực hiện theo các điều khoản trên. "
        "Mọi thay đổi phải được lập thành phụ lục có chữ ký của cả hai bên."
    )
    document.add_paragraph("Đại diện Bên mua: Nguyễn Văn Minh")
    document.add_paragraph(f"Đại diện Bên bán: {SUPPLIER.contact_person}")

    path = output_dir / "supplier_contract_viet_xanh.docx"
    document.save(str(path))
    normalize_office_zip(path)
    return path


def _draw_invoice_page(page: pymupdf.Page, invoice: Invoice) -> None:
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 24, PAGE_WIDTH - MARGIN, 40),
        SYNTHETIC_LABEL,
        fontsize=7.5,
        bold=True,
        color=(0.55, 0.1, 0.1),
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 46, PAGE_WIDTH - MARGIN, 72),
        "HÓA ĐƠN GIÁ TRỊ GIA TĂNG",
        fontsize=16,
        bold=True,
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 80, PAGE_WIDTH - MARGIN, 112),
        f"Số hóa đơn: {invoice.number}    Ngày lập: {invoice.issued_date}",
        fontsize=10.5,
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 124, PAGE_WIDTH - MARGIN, 180),
        f"Đơn vị bán hàng: {COMPANY_NAME}\n"
        f"Địa chỉ: {COMPANY_ADDRESS}\n"
        f"Mã số thuế: {COMPANY_TAX_CODE}",
        fontsize=9.5,
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, 188, PAGE_WIDTH - MARGIN, 244),
        f"Người mua hàng: {invoice.customer_name}\n"
        f"Địa chỉ: {invoice.customer_address}\n"
        f"Mã số thuế: {invoice.tax_code}",
        fontsize=9.5,
    )
    rows: list[tuple[str, ...]] = [
        ("STT", "Mã hàng", "Tên hàng hóa", "SL", "Đơn giá", "Thành tiền")
    ]
    for item_index, item in enumerate(invoice.items, start=1):
        rows.append(
            (
                str(item_index),
                item.product_code,
                item.product_name,
                str(item.quantity),
                format_vnd(item.unit_price_vnd),
                format_vnd(item.line_total_vnd),
            )
        )
    bottom = _draw_table(
        page,
        top=252,
        col_widths=(32.0, 62.0, 185.0, 36.0, 78.0, 90.0),
        rows=rows,
        fontsize=8.0,
        row_height=24.0,
    )
    _insert_text(
        page,
        pymupdf.Rect(300, bottom + 14, PAGE_WIDTH - MARGIN, bottom + 96),
        f"Cộng tiền hàng: {format_vnd(invoice.subtotal_vnd)} đồng\n"
        f"Thuế GTGT ({invoice.vat_percent}%): {format_vnd(invoice.vat_vnd)} đồng\n"
        f"Tổng cộng thanh toán: {format_vnd(invoice.total_vnd)} đồng",
        fontsize=10,
        bold=True,
    )
    _insert_text(
        page,
        pymupdf.Rect(MARGIN, bottom + 120, 290, bottom + 180),
        "Người mua hàng\n(Ký, ghi rõ họ tên)",
        fontsize=9.5,
    )
    _insert_text(
        page,
        pymupdf.Rect(300, bottom + 120, PAGE_WIDTH - MARGIN, bottom + 180),
        "Người bán hàng\n(Ký, ghi rõ họ tên)",
        fontsize=9.5,
    )


def _normalize_scanned_image_resources(
    document: pymupdf.Document,
    page: pymupdf.Page,
) -> None:
    resources_type, resources_value = document.xref_get_key(page.xref, "Resources")
    if resources_type != "xref":
        return
    resources_xref = int(resources_value.split()[0])
    xobject_type, xobject_value = document.xref_get_key(resources_xref, "XObject")
    if xobject_type != "dict":
        return
    entries = re.findall(r"(/[^\s<>\[\]()]+)\s+(\d+\s+\d+\s+R)", xobject_value)
    if len(entries) != 1:
        return
    old_name, image_target = entries[0]
    # PyMuPDF 2.3 randomizes image XObject names; normalize the name and use site.
    document.xref_set_key(resources_xref, "XObject", f"<</Im0 {image_target}>>")
    for content_xref in page.get_contents():
        stream = document.xref_stream(content_xref)
        updated = stream.replace(old_name.encode(), b"/Im0")
        if updated != stream:
            document.update_stream(content_xref, updated)


def _generate_scanned_invoice(invoice: Invoice, output_dir: Path) -> Path:
    source = pymupdf.open()
    source_page = source.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    _draw_invoice_page(source_page, invoice)
    pixmap = source_page.get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
    image_bytes = pixmap.tobytes("png")
    source.close()

    scanned = pymupdf.open()
    scanned_page = scanned.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    scanned_page.insert_image(scanned_page.rect, stream=image_bytes)
    _normalize_scanned_image_resources(scanned, scanned_page)
    path = output_dir / f"invoice_{invoice.number}.pdf"
    _save_pdf(scanned, path)
    return path


def generate_documents(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, customer in enumerate(CUSTOMERS, start=1):
        paths.append(_generate_customer_contract(customer, index, output_dir))
    paths.append(_generate_supplier_contract(output_dir))
    paths.append(_generate_price_list(output_dir))
    paths.append(_generate_policy(output_dir))
    for invoice in INVOICES:
        paths.append(_generate_scanned_invoice(invoice, output_dir))
    return sorted(paths)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic document corpus")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "generated",
    )
    args = parser.parse_args()
    for path in generate_documents(args.output_dir):
        print(path)


if __name__ == "__main__":
    main()
