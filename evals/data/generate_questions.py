from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from evals.data.catalog import CUSTOMERS, INVOICES, PRODUCTS, Customer
from evals.data.generate_documents import (
    CONTRACT_PAGE_DISCOUNT,
    CONTRACT_PAGE_PAYMENT,
    POLICY_PAGE_EXPENSE_APPROVAL,
    POLICY_PAGE_LEAVE,
    POLICY_PAGE_RETURNS,
    format_percent,
    format_vnd,
)
from evals.data.generate_spreadsheets import (
    generate_expense_rows,
    generate_inventory_rows,
    generate_sales_rows,
)
from evals.questions.schema import (
    REFUSAL_ANSWER,
    Question,
    QuestionType,
    validate_question_set,
)

DEFAULT_QUESTION_PATH = Path(__file__).resolve().parents[1] / "questions" / "questions.jsonl"
TEST_IDS = {
    "q001",
    "q004",
    "q007",
    "q010",
    "q016",
    "q019",
    "q022",
    "q025",
    "q031",
    "q035",
    "q039",
    "q043",
    "q047",
    "q056",
    "q060",
}


def _discount_percent(customer: Customer, revenue: int) -> float:
    for tier in customer.discount_tiers:
        if revenue < tier.min_amount_vnd:
            continue
        if tier.max_amount_vnd is None or revenue <= tier.max_amount_vnd:
            return tier.discount_percent
    raise ValueError(f"No discount tier for {customer.name} at revenue {revenue}")


def _approval_role(amount: int) -> str:
    if amount < 500_000:
        return "Nhân viên tự phê duyệt"
    if amount <= 5_000_000:
        return "Trưởng nhóm phê duyệt"
    if amount <= 20_000_000:
        return "Giám đốc phê duyệt"
    return "Giám đốc và kế toán trưởng phê duyệt"


def generate_questions() -> list[Question]:
    sales_rows = generate_sales_rows()
    expense_rows = generate_expense_rows()
    inventory_rows = generate_inventory_rows()
    products_by_code = {product.code: product for product in PRODUCTS}

    monthly_revenue: dict[int, int] = defaultdict(int)
    customer_revenue: dict[str, int] = defaultdict(int)
    customer_quarter_revenue: dict[tuple[str, int], int] = defaultdict(int)
    customer_month_revenue: dict[tuple[str, int], int] = defaultdict(int)
    product_quantity: dict[str, int] = defaultdict(int)
    quarter_revenue: dict[int, int] = defaultdict(int)
    for order_date, customer_name, product_code, quantity, unit_price in sales_rows:
        revenue = quantity * unit_price
        quarter = (order_date.month - 1) // 3 + 1
        monthly_revenue[order_date.month] += revenue
        customer_revenue[customer_name] += revenue
        customer_quarter_revenue[(customer_name, quarter)] += revenue
        customer_month_revenue[(customer_name, order_date.month)] += revenue
        product_quantity[product_code] += quantity
        quarter_revenue[quarter] += revenue

    expense_category_total: dict[str, int] = defaultdict(int)
    total_expenses = 0
    for _, category, _, amount, _ in expense_rows:
        expense_category_total[category] += amount
        total_expenses += amount

    inventory_by_product_warehouse: dict[tuple[str, str], int] = {}
    inventory_by_product: dict[str, int] = defaultdict(int)
    for product_code, _, warehouse, quantity, _ in inventory_rows:
        inventory_by_product_warehouse[(product_code, warehouse)] = quantity
        inventory_by_product[product_code] += quantity

    questions: list[Question] = []

    def add(
        question_type: QuestionType,
        text: str,
        expected_answer: str,
        *,
        source_file: str | None = None,
        source_page: int | None = None,
        reference_calculation: str | None = None,
    ) -> None:
        question_id = f"q{len(questions) + 1:03d}"
        questions.append(
            Question(
                id=question_id,
                type=question_type,
                question=text,
                expected_answer=expected_answer,
                source_file=source_file,
                source_page=source_page,
                reference_calculation=reference_calculation,
                split="test" if question_id in TEST_IDS else "dev",
            )
        )

    # 15 document lookup questions: q001-q015.
    for customer in CUSTOMERS:
        add(
            "document_lookup",
            f"Thời hạn thanh toán trong hợp đồng với khách hàng {customer.short_name} "
            "là bao nhiêu ngày?",
            f"{customer.payment_term_days} ngày",
            source_file=f"customer_contract_{customer.key}.pdf",
            source_page=CONTRACT_PAGE_PAYMENT,
        )

    discount_samples = (
        (CUSTOMERS[0], 200_000_000),
        (CUSTOMERS[1], 200_000_000),
        (CUSTOMERS[2], 100_000_000),
    )
    for customer, sample_revenue in discount_samples:
        percent = _discount_percent(customer, sample_revenue)
        add(
            "document_lookup",
            f"Khách hàng {customer.short_name} được chiết khấu bao nhiêu phần trăm "
            f"khi doanh số thanh toán tháng đạt {format_vnd(sample_revenue)} đồng?",
            format_percent(percent),
            source_file=f"customer_contract_{customer.key}.pdf",
            source_page=CONTRACT_PAGE_DISCOUNT,
        )

    add(
        "document_lookup",
        "Số lượng đặt hàng tối thiểu cho mỗi mã sản phẩm trong hợp đồng nhà cung cấp "
        "Việt Xanh là bao nhiêu?",
        "50 đơn vị cho mỗi mã sản phẩm",
        source_file="supplier_contract_viet_xanh.docx",
        source_page=1,
    )
    add(
        "document_lookup",
        "Giá trong hợp đồng nhà cung cấp Việt Xanh có hiệu lực đến ngày nào?",
        "31/12/2026",
        source_file="supplier_contract_viet_xanh.docx",
        source_page=1,
    )
    add(
        "document_lookup",
        "Theo chính sách nội bộ, khách hàng được đổi trả hàng trong vòng bao nhiêu ngày?",
        "7 ngày",
        source_file="internal_policy.pdf",
        source_page=POLICY_PAGE_RETURNS,
    )
    add(
        "document_lookup",
        "Theo chính sách nội bộ, nhân viên chính thức có bao nhiêu ngày nghỉ phép năm?",
        "12 ngày",
        source_file="internal_policy.pdf",
        source_page=POLICY_PAGE_LEAVE,
    )
    for invoice in INVOICES:
        add(
            "document_lookup",
            f"Tổng tiền thanh toán trên hóa đơn {invoice.number} là bao nhiêu?",
            f"{format_vnd(invoice.total_vnd)} đồng",
            source_file=f"invoice_{invoice.number}.pdf",
            source_page=1,
        )

    # 15 calculation questions: q016-q030.
    best_month, best_month_revenue = max(monthly_revenue.items(), key=lambda item: item[1])
    add(
        "calculation",
        "Doanh thu tháng nào cao nhất trong năm 2026?",
        f"Tháng {best_month:02d}/2026 ({format_vnd(best_month_revenue)} đồng)",
        reference_calculation=(
            "Tổng Đơn giá * Số lượng theo từng tháng trong sheet Đơn hàng; "
            f"tháng {best_month:02d} cao nhất với {format_vnd(best_month_revenue)} đồng"
        ),
    )
    for customer in CUSTOMERS:
        total = customer_revenue[customer.name]
        add(
            "calculation",
            f"Tổng doanh thu năm 2026 của khách hàng {customer.short_name} là bao nhiêu?",
            f"{format_vnd(total)} đồng",
            reference_calculation=(
                f"Tổng Đơn giá * Số lượng của các dòng có Khách hàng = '{customer.name}' "
                f"trong năm 2026 = {format_vnd(total)} đồng"
            ),
        )
    for product_code in ("HH-001", "HH-020", "HH-060"):
        product = products_by_code[product_code]
        quantity = product_quantity[product_code]
        add(
            "calculation",
            f"Tổng số lượng đã bán của mã hàng {product_code} trong năm 2026 là bao nhiêu?",
            f"{quantity} {product.unit}",
            reference_calculation=(
                f"Tổng Số lượng của các dòng có Mã hàng = '{product_code}' "
                f"trong sheet Đơn hàng = {quantity} {product.unit}"
            ),
        )
    for category in ("Vận chuyển", "Quảng cáo"):
        total = expense_category_total[category]
        add(
            "calculation",
            f"Tổng chi phí loại '{category}' trong năm 2026 là bao nhiêu?",
            f"{format_vnd(total)} đồng",
            reference_calculation=(
                f"Tổng Số tiền của các dòng có Loại chi phí = '{category}' "
                f"trong tệp expenses_2026.csv = {format_vnd(total)} đồng"
            ),
        )
    add(
        "calculation",
        "Tổng toàn bộ chi phí năm 2026 là bao nhiêu?",
        f"{format_vnd(total_expenses)} đồng",
        reference_calculation=(
            f"Tổng Số tiền của toàn bộ 600 dòng trong expenses_2026.csv = "
            f"{format_vnd(total_expenses)} đồng"
        ),
    )
    for product_code, warehouse in (("HH-010", "Kho Đà Nẵng"), ("HH-050", "Kho Đà Nẵng")):
        product = products_by_code[product_code]
        quantity = inventory_by_product_warehouse[(product_code, warehouse)]
        add(
            "calculation",
            f"Số lượng tồn kho của mã hàng {product_code} tại {warehouse} là bao nhiêu?",
            f"{quantity} {product.unit}",
            reference_calculation=(
                f"Tra sheet Tồn kho với Mã hàng = '{product_code}' và Kho = '{warehouse}' "
                f"= {quantity} {product.unit}"
            ),
        )
    product_030 = products_by_code["HH-030"]
    quantity_030 = inventory_by_product["HH-030"]
    add(
        "calculation",
        "Tổng số lượng tồn kho của mã hàng HH-030 trên tất cả các kho là bao nhiêu?",
        f"{quantity_030} {product_030.unit}",
        reference_calculation=(
            f"Tổng Số lượng tồn của các dòng có Mã hàng = 'HH-030' trên 3 kho "
            f"= {quantity_030} {product_030.unit}"
        ),
    )
    for quarter in (1, 3):
        total = quarter_revenue[quarter]
        add(
            "calculation",
            f"Tổng doanh thu quý {quarter} năm 2026 là bao nhiêu?",
            f"{format_vnd(total)} đồng",
            reference_calculation=(
                f"Tổng Đơn giá * Số lượng của các dòng thuộc quý {quarter}/2026 "
                f"= {format_vnd(total)} đồng"
            ),
        )

    # 20 mixed questions: q031-q050.
    for customer in CUSTOMERS:
        for quarter in range(1, 5):
            quarter_revenue_total = customer_quarter_revenue[(customer.name, quarter)]
            month_parts: list[str] = []
            discount_amount = 0
            for month in range((quarter - 1) * 3 + 1, quarter * 3 + 1):
                month_revenue = customer_month_revenue[(customer.name, month)]
                percent = _discount_percent(customer, month_revenue)
                month_discount = int(round(month_revenue * percent / 100))
                discount_amount += month_discount
                month_parts.append(
                    f"tháng {month:02d}/2026: doanh thu {format_vnd(month_revenue)} đồng, "
                    f"mức chiết khấu {format_percent(percent)}, "
                    f"giảm giá {format_vnd(month_discount)} đồng"
                )
            add(
                "mixed",
                "Áp dụng mức chiết khấu trong hợp đồng của khách hàng "
                f"{customer.short_name} vào doanh thu quý {quarter}/2026 thì tổng giảm giá "
                "là bao nhiêu?",
                f"{format_vnd(discount_amount)} đồng",
                source_file=f"customer_contract_{customer.key}.pdf",
                source_page=CONTRACT_PAGE_DISCOUNT,
                reference_calculation=(
                    f"Doanh thu quý {quarter}/2026 của {customer.name} = "
                    f"{format_vnd(quarter_revenue_total)} đồng; hợp đồng áp dụng mức "
                    "chiết khấu theo tổng doanh số thanh toán trong tháng: "
                    f"{'; '.join(month_parts)}; tổng giảm giá = "
                    f"{format_vnd(discount_amount)} đồng"
                ),
            )

    approval_categories = ("Vận chuyển", "Tiếp khách", "Quảng cáo", "Bảo trì kho")
    for category in approval_categories:
        for month, want_largest in ((1, True), (7, False)):
            matching_amounts = [
                amount
                for expense_date, row_category, _, amount, _ in expense_rows
                if row_category == category and expense_date.month == month
            ]
            if not matching_amounts:
                raise ValueError(f"No expenses for {category} in month {month}")
            amount = max(matching_amounts) if want_largest else min(matching_amounts)
            approver = _approval_role(amount)
            label = "lớn nhất" if want_largest else "nhỏ nhất"
            add(
                "mixed",
                f"Khoản chi {label} thuộc loại '{category}' trong tháng {month:02d}/2026 "
                "là bao nhiêu và theo chính sách nội bộ khoản chi này cần ai phê duyệt?",
                f"{format_vnd(amount)} đồng; {approver}",
                source_file="internal_policy.pdf",
                source_page=POLICY_PAGE_EXPENSE_APPROVAL,
                reference_calculation=(
                    f"Khoản chi {label} của Loại chi phí = '{category}' trong tháng "
                    f"{month:02d}/2026 = {format_vnd(amount)} đồng; đối chiếu bảng phê duyệt "
                    f"chi phí trong chính sách nội bộ: {approver}"
                ),
            )

    # 10 unanswerable questions: q051-q060.
    unanswerable_questions = (
        "Khách hàng D được chiết khấu bao nhiêu phần trăm?",
        "Chính sách thưởng Tết 2026 của công ty là gì?",
        "Hợp đồng với khách hàng E có thời hạn thanh toán bao nhiêu ngày?",
        "Mức lương tối thiểu của nhân viên kho là bao nhiêu?",
        "Sản phẩm HH-999 có giá bao nhiêu?",
        "Kho Hải Phòng còn bao nhiêu thùng nước lau sàn Hương Sen?",
        "Công ty có bao nhiêu chi nhánh tại Cần Thơ?",
        "Chính sách bảo hiểm sức khỏe cho nhân viên là gì?",
        "Khách hàng Bình Minh có bao nhiêu nhân viên?",
        "Doanh thu năm 2025 của công ty là bao nhiêu?",
    )
    for text in unanswerable_questions:
        add("unanswerable", text, REFUSAL_ANSWER)

    validate_question_set(questions)
    return questions


def write_questions(path: Path, questions: list[Question]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [question.model_dump_json() for question in questions]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the evaluation question set")
    parser.add_argument("--output", type=Path, default=DEFAULT_QUESTION_PATH)
    args = parser.parse_args()
    questions = generate_questions()
    write_questions(args.output, questions)
    print(f"Wrote {len(questions)} questions to {args.output}")


if __name__ == "__main__":
    main()
