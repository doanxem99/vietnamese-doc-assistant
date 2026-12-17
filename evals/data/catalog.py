from __future__ import annotations

from dataclasses import dataclass
from random import Random

COMPANY_NAME = "Công ty TNHH Phân phối Hàng gia dụng Minh An"
COMPANY_ADDRESS = "Số 18 đường Trần Phú, phường Hải Châu, thành phố Đà Nẵng"
COMPANY_TAX_CODE = "0401234567"
COMPANY_PHONE = "0236 3888 246"
COMPANY_EMAIL = "ketoan@minhan-synthetic.vn"
COMPANY_REPRESENTATIVE = "Nguyễn Văn Minh"
COMPANY_REPRESENTATIVE_TITLE = "Giám đốc"


@dataclass(frozen=True)
class DiscountTier:
    min_amount_vnd: int
    max_amount_vnd: int | None
    discount_percent: float


@dataclass(frozen=True)
class Customer:
    key: str
    code: str
    name: str
    short_name: str
    contact_person: str
    address: str
    tax_code: str
    payment_term_days: int
    discount_tiers: tuple[DiscountTier, ...]
    delivery_term: str
    penalty_rate: str


@dataclass(frozen=True)
class Product:
    code: str
    name: str
    category: str
    unit: str
    price_vnd: int


@dataclass(frozen=True)
class Supplier:
    name: str
    contact_person: str
    address: str
    tax_code: str
    min_order_quantity: int
    bulky_min_order_quantity: int
    price_valid_from: str
    price_valid_to: str
    review_frequency: str


@dataclass(frozen=True)
class InvoiceItem:
    product_code: str
    product_name: str
    unit: str
    quantity: int
    unit_price_vnd: int
    line_total_vnd: int


@dataclass(frozen=True)
class Invoice:
    number: str
    issued_date: str
    customer_name: str
    customer_address: str
    tax_code: str
    items: tuple[InvoiceItem, ...]
    subtotal_vnd: int
    vat_percent: int
    vat_vnd: int
    total_vnd: int


CUSTOMERS: tuple[Customer, ...] = (
    Customer(
        key="an_nhien",
        code="KH-001",
        name="Công ty TNHH Bán lẻ An Nhiên",
        short_name="An Nhiên",
        contact_person="Trần Thị Lan",
        address="Số 42 đường Nguyễn Văn Linh, quận Thanh Khê, thành phố Đà Nẵng",
        tax_code="0402345678",
        payment_term_days=30,
        discount_tiers=(
            DiscountTier(0, 100_000_000, 3.0),
            DiscountTier(100_000_001, 300_000_000, 6.0),
            DiscountTier(300_000_001, None, 9.0),
        ),
        delivery_term="Giao hàng trong vòng 48 giờ kể từ khi xác nhận đơn hàng.",
        penalty_rate="0,05%/ngày",
    ),
    Customer(
        key="binh_minh",
        code="KH-002",
        name="Công ty CP Thương mại Bình Minh",
        short_name="Bình Minh",
        contact_person="Lê Quang Huy",
        address="Số 75 đường Điện Biên Phủ, quận Thanh Khê, thành phố Đà Nẵng",
        tax_code="0403456789",
        payment_term_days=45,
        discount_tiers=(
            DiscountTier(0, 150_000_000, 4.0),
            DiscountTier(150_000_001, 400_000_000, 7.0),
            DiscountTier(400_000_001, None, 10.0),
        ),
        delivery_term="Giao hàng trong vòng 72 giờ kể từ khi xác nhận đơn hàng.",
        penalty_rate="0,1%/ngày",
    ),
    Customer(
        key="hong_phuc",
        code="KH-003",
        name="Cửa hàng Tạp hóa Hồng Phúc",
        short_name="Hồng Phúc",
        contact_person="Phạm Thị Hồng",
        address="Số 12 đường Hoàng Diệu, quận Hải Châu, thành phố Đà Nẵng",
        tax_code="0404567890",
        payment_term_days=15,
        discount_tiers=(
            DiscountTier(0, 50_000_000, 2.0),
            DiscountTier(50_000_001, 150_000_000, 5.0),
            DiscountTier(150_000_001, None, 8.0),
        ),
        delivery_term="Giao hàng trong vòng 24 giờ kể từ khi xác nhận đơn hàng.",
        penalty_rate="0,03%/ngày",
    ),
)

SUPPLIER = Supplier(
    name="Công ty TNHH Sản xuất Nhựa Việt Xanh",
    contact_person="Đỗ Minh Tuấn",
    address="Khu công nghiệp Hòa Khánh, quận Liên Chiểu, thành phố Đà Nẵng",
    tax_code="0405678901",
    min_order_quantity=50,
    bulky_min_order_quantity=20,
    price_valid_from="01/01/2026",
    price_valid_to="31/12/2026",
    review_frequency="mỗi quý",
)

_PRODUCT_GROUPS: tuple[
    tuple[str, int, int, tuple[tuple[str, str], ...]],
    ...,
] = (
    (
        "Vệ sinh nhà cửa",
        35_000,
        180_000,
        (
            ("Nước lau sàn Hương Sen", "chai"),
            ("Nước lau sàn Hương Chanh", "chai"),
            ("Nước tẩy bồn cầu Tinh Khiết", "chai"),
            ("Nước tẩy bồn cầu Bạc Hà", "chai"),
            ("Nước rửa kính Trong Veo", "chai"),
            ("Nước rửa kính Hương Cam", "chai"),
            ("Bột giặt Mềm Mại", "gói"),
            ("Bột giặt Hương Nắng", "gói"),
            ("Nước xả vải Mây Trắng", "chai"),
            ("Nước xả vải Hương Trà", "chai"),
        ),
    ),
    (
        "Nhà bếp",
        25_000,
        120_000,
        (
            ("Nước rửa chén Chanh Xanh", "chai"),
            ("Nước rửa chén Gừng Ấm", "chai"),
            ("Miếng rửa bát Sợi Tre", "gói"),
            ("Miếng rửa bát Sợi Bạc", "gói"),
            ("Khăn lau bếp Vi Sợi", "cái"),
            ("Khăn lau bếp Cotton", "cái"),
            ("Màng bọc thực phẩm An Toàn", "cuộn"),
            ("Giấy bạc nướng Bếp Vàng", "cuộn"),
            ("Túi đựng thực phẩm Tự Hủy", "gói"),
            ("Hộp đựng gia vị Thủy Tinh", "cái"),
        ),
    ),
    (
        "Lưu trữ",
        45_000,
        250_000,
        (
            ("Hộp nhựa đựng đồ 5 lít", "cái"),
            ("Hộp nhựa đựng đồ 10 lít", "cái"),
            ("Hộp nhựa đựng đồ 20 lít", "cái"),
            ("Giỏ đựng đồ Đan Mây", "cái"),
            ("Giỏ đựng đồ Vải Linen", "cái"),
            ("Kệ nhựa để đồ 3 tầng", "bộ"),
            ("Kệ nhựa để đồ 4 tầng", "bộ"),
            ("Móc treo tường Đa Năng", "bộ"),
            ("Móc treo quần áo Nhựa Dẻo", "bộ"),
            ("Túi hút chân không Lưu Trữ", "bộ"),
        ),
    ),
    (
        "Chăm sóc cá nhân",
        30_000,
        150_000,
        (
            ("Dầu gội thảo mộc Bồ Kết", "chai"),
            ("Dầu gội thảo mộc Sả Chanh", "chai"),
            ("Sữa tắm Hương Oải Hương", "chai"),
            ("Sữa tắm Hương Bưởi", "chai"),
            ("Kem đánh răng Thảo Mộc", "tuýp"),
            ("Kem đánh răng Bạc Hà", "tuýp"),
            ("Bàn chải đánh răng Mềm", "cái"),
            ("Bàn chải đánh răng Trẻ Em", "cái"),
            ("Nước rửa tay Hương Quế", "chai"),
            ("Nước rửa tay Hương Trà", "chai"),
        ),
    ),
    (
        "Giấy và khăn",
        18_000,
        120_000,
        (
            ("Giấy vệ sinh 2 lớp", "gói"),
            ("Giấy vệ sinh 3 lớp", "gói"),
            ("Giấy ăn mềm Mây Xanh", "gói"),
            ("Giấy ăn cao cấp Hoa Sen", "gói"),
            ("Khăn giấy ướt cho bé", "gói"),
            ("Khăn giấy ướt kháng khuẩn", "gói"),
            ("Khăn mặt Cotton Mềm", "cái"),
            ("Khăn tắm Cotton Dày", "cái"),
            ("Giấy lau đa năng", "cuộn"),
            ("Khăn lau kính Siêu Thấm", "cái"),
        ),
    ),
    (
        "Đồ dùng văn phòng",
        8_000,
        160_000,
        (
            ("Bút bi xanh Nét Mực", "cây"),
            ("Bút bi đỏ Nét Mực", "cây"),
            ("Sổ tay bìa cứng A5", "quyển"),
            ("Sổ tay bìa cứng A4", "quyển"),
            ("Giấy in A4 70gsm", "ram"),
            ("Giấy in A4 80gsm", "ram"),
            ("Kẹp bướm 25mm", "hộp"),
            ("Kẹp bướm 41mm", "hộp"),
            ("Băng keo trong 5cm", "cuộn"),
            ("Hộp đựng tài liệu Nhựa Cứng", "cái"),
        ),
    ),
    (
        "Đồ gia dụng",
        25_000,
        220_000,
        (
            ("Chổi quét nhà Sợi Mềm", "cây"),
            ("Chổi quét nhà Sợi Cứng", "cây"),
            ("Cây lau nhà Xoay 360", "bộ"),
            ("Cây lau nhà Microfiber", "bộ"),
            ("Thùng rác nhựa 10 lít", "cái"),
            ("Thùng rác nhựa 20 lít", "cái"),
            ("Chậu nhựa đa năng", "cái"),
            ("Rổ nhựa đựng đồ", "cái"),
            ("Mắc áo inox Đôi", "bộ"),
            ("Bộ móc treo inox 6 cái", "bộ"),
        ),
    ),
    (
        "Đồ dùng trẻ em",
        35_000,
        180_000,
        (
            ("Bình nước trẻ em 500ml", "cái"),
            ("Bình nước trẻ em 750ml", "cái"),
            ("Bộ thìa dĩa ăn dặm", "bộ"),
            ("Bát ăn dặm chống trượt", "cái"),
            ("Khăn ăn cho bé", "gói"),
            ("Yếm ăn Silicon", "cái"),
            ("Bàn chải tập đánh răng", "cái"),
            ("Ca đong nước cho bé", "cái"),
            ("Hộp đựng đồ ăn dặm", "hộp"),
            ("Bộ cốc tập uống 2 ngăn", "bộ"),
        ),
    ),
)


def _build_products() -> tuple[Product, ...]:
    rng = Random(20261217)
    products: list[Product] = []
    for category, low_price, high_price, entries in _PRODUCT_GROUPS:
        for name, unit in entries:
            code = f"HH-{len(products) + 1:03d}"
            price = rng.randrange(low_price, high_price + 1, 1000)
            products.append(
                Product(
                    code=code,
                    name=name,
                    category=category,
                    unit=unit,
                    price_vnd=price,
                )
            )
    return tuple(products)


PRODUCTS: tuple[Product, ...] = _build_products()
_PRODUCT_BY_CODE: dict[str, Product] = {product.code: product for product in PRODUCTS}


def _invoice_item(product_code: str, quantity: int) -> InvoiceItem:
    product = _PRODUCT_BY_CODE[product_code]
    return InvoiceItem(
        product_code=product.code,
        product_name=product.name,
        unit=product.unit,
        quantity=quantity,
        unit_price_vnd=product.price_vnd,
        line_total_vnd=product.price_vnd * quantity,
    )


def _build_invoice(
    number: str,
    issued_date: str,
    customer_index: int,
    items: tuple[tuple[str, int], ...],
    *,
    vat_percent: int = 8,
) -> Invoice:
    customer = CUSTOMERS[customer_index]
    invoice_items = tuple(_invoice_item(code, quantity) for code, quantity in items)
    subtotal = sum(item.line_total_vnd for item in invoice_items)
    vat = int(round(subtotal * vat_percent / 100))
    return Invoice(
        number=number,
        issued_date=issued_date,
        customer_name=customer.name,
        customer_address=customer.address,
        tax_code=customer.tax_code,
        items=invoice_items,
        subtotal_vnd=subtotal,
        vat_percent=vat_percent,
        vat_vnd=vat,
        total_vnd=subtotal + vat,
    )


INVOICES: tuple[Invoice, ...] = (
    _build_invoice(
        "HD-2026-001",
        "03/02/2026",
        0,
        (("HH-001", 40), ("HH-011", 60), ("HH-021", 25)),
    ),
    _build_invoice(
        "HD-2026-002",
        "18/03/2026",
        1,
        (("HH-031", 50), ("HH-041", 80), ("HH-051", 30), ("HH-061", 100)),
    ),
    _build_invoice(
        "HD-2026-003",
        "07/05/2026",
        2,
        (("HH-071", 35), ("HH-002", 45), ("HH-012", 50)),
    ),
    _build_invoice(
        "HD-2026-004",
        "22/08/2026",
        0,
        (("HH-022", 20), ("HH-032", 60), ("HH-042", 70), ("HH-052", 40)),
    ),
    _build_invoice(
        "HD-2026-005",
        "14/11/2026",
        1,
        (("HH-062", 120), ("HH-072", 25), ("HH-003", 30)),
    ),
)
