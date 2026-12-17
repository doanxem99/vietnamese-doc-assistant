from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random

from openpyxl import Workbook

from evals.data.archive import normalize_office_zip
from evals.data.catalog import CUSTOMERS, PRODUCTS

FIXED_TIMESTAMP = datetime(2026, 1, 5, 8, 0, 0)
SYNTHETIC_LABEL = "DỮ LIỆU TỔNG HỢP (SYNTHETIC) - KHÔNG PHẢI DỮ LIỆU THẬT"
WAREHOUSES = ("Kho Đà Nẵng", "Kho Hà Nội", "Kho Hồ Chí Minh")
EXPENSE_CATEGORIES = (
    "Vận chuyển",
    "Tiếp khách",
    "Văn phòng phẩm",
    "Điện nước",
    "Quảng cáo",
    "Bảo trì kho",
    "Lương thời vụ",
    "Thuê xe",
)
APPROVERS = ("Nguyễn Văn Minh", "Trần Thị Lan", "Lê Quang Huy", "Phạm Thị Hồng")


def _configure_workbook(workbook: Workbook, title: str) -> None:
    workbook.properties.title = title
    workbook.properties.subject = "Synthetic data for the Vietnamese document assistant"
    workbook.properties.creator = "Synthetic Data Generator"
    workbook.properties.lastModifiedBy = "Synthetic Data Generator"
    workbook.properties.created = FIXED_TIMESTAMP
    workbook.properties.modified = FIXED_TIMESTAMP


def generate_sales_rows() -> list[tuple[date, str, str, int, int]]:
    rng = Random(20261218)
    start_date = date(2026, 1, 1)
    rows: list[tuple[date, str, str, int, int]] = []
    for _ in range(3000):
        order_date = start_date + timedelta(days=rng.randrange(365))
        customer = CUSTOMERS[rng.randrange(len(CUSTOMERS))]
        product = PRODUCTS[rng.randrange(len(PRODUCTS))]
        quantity = rng.randint(1, 60)
        rows.append((order_date, customer.name, product.code, quantity, product.price_vnd))
    return rows


def _generate_sales_workbook(output_dir: Path) -> Path:
    workbook = Workbook()
    _configure_workbook(workbook, "Sales 2026 - Synthetic data")
    orders_sheet = workbook.active
    assert orders_sheet is not None
    orders_sheet.title = "Đơn hàng"
    orders_sheet.append(["Ngày đặt", "Khách hàng", "Mã hàng", "Số lượng", "Đơn giá"])
    for row in generate_sales_rows():
        orders_sheet.append(list(row))
    for cell in orders_sheet["A"][1:]:
        cell.number_format = "dd/mm/yyyy"
    orders_sheet.freeze_panes = "A2"
    for column, width in zip("ABCDE", (14, 36, 12, 12, 14), strict=True):
        orders_sheet.column_dimensions[column].width = width

    customers_sheet = workbook.create_sheet("Khách hàng")
    customers_sheet.append([SYNTHETIC_LABEL])
    customers_sheet.append(
        [
            "Mã khách hàng",
            "Tên khách hàng",
            "Điều khoản thanh toán (ngày)",
            "Địa chỉ",
            "Mã số thuế",
        ]
    )
    for customer in CUSTOMERS:
        customers_sheet.append(
            [
                customer.code,
                customer.name,
                customer.payment_term_days,
                customer.address,
                customer.tax_code,
            ]
        )

    path = output_dir / "sales_2026.xlsx"
    workbook.save(str(path))
    normalize_office_zip(path)
    return path


def _format_expense_date(value: date, rng: Random) -> str:
    mode = rng.randrange(3)
    if mode == 0:
        return value.strftime("%d/%m/%Y")
    if mode == 1:
        return value.strftime("%Y-%m-%d")
    return value.strftime("%d-%m-%Y")


def _format_expense_amount(amount: int, rng: Random) -> str:
    dotted = f"{amount:,}".replace(",", ".")
    mode = rng.randrange(3)
    if mode == 0:
        return dotted
    if mode == 1:
        return f"{dotted} đ"
    return str(amount)


def generate_expense_rows() -> list[tuple[date, str, str, int, str]]:
    rng = Random(20261219)
    start_date = date(2026, 1, 1)
    rows: list[tuple[date, str, str, int, str]] = []
    for index in range(1, 601):
        expense_date = start_date + timedelta(days=rng.randrange(365))
        category = EXPENSE_CATEGORIES[rng.randrange(len(EXPENSE_CATEGORIES))]
        amount = rng.randrange(50_000, 15_000_001, 1000)
        approver = APPROVERS[rng.randrange(len(APPROVERS))]
        description = (
            f"Chi phí {category.lower()} tháng {expense_date.month:02d} - CP-2026-{index:04d}"
        )
        rows.append((expense_date, category, description, amount, approver))
    return rows


def _generate_expenses_csv(output_dir: Path) -> Path:
    format_rng = Random(20261221)
    path = output_dir / "expenses_2026.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["Ngày", "Loại chi phí", "Mô tả", "Số tiền", "Người duyệt", "Nguồn dữ liệu"]
        )
        for expense_date, category, description, amount, approver in generate_expense_rows():
            writer.writerow(
                [
                    _format_expense_date(expense_date, format_rng),
                    category,
                    description,
                    _format_expense_amount(amount, format_rng),
                    approver,
                    SYNTHETIC_LABEL,
                ]
            )
    return path


def generate_inventory_rows() -> list[tuple[str, str, str, int, str]]:
    rng = Random(20261220)
    rows: list[tuple[str, str, str, int, str]] = []
    for product in PRODUCTS:
        for warehouse in WAREHOUSES:
            rows.append(
                (
                    product.code,
                    product.name,
                    warehouse,
                    rng.randrange(0, 501),
                    product.unit,
                )
            )
    return rows


def _generate_inventory_workbook(output_dir: Path) -> Path:
    workbook = Workbook()
    _configure_workbook(workbook, "Inventory - Synthetic data")
    stock_sheet = workbook.active
    assert stock_sheet is not None
    stock_sheet.title = "Tồn kho"
    stock_sheet.append(["Mã hàng", "Tên hàng", "Kho", "Số lượng tồn", "Đơn vị"])
    for row in generate_inventory_rows():
        stock_sheet.append(list(row))
    stock_sheet.freeze_panes = "A2"
    for column, width in zip("ABCDE", (12, 34, 20, 16, 10), strict=True):
        stock_sheet.column_dimensions[column].width = width

    info_sheet = workbook.create_sheet("Thông tin")
    info_sheet.append([SYNTHETIC_LABEL])
    info_sheet.append(["Nguồn", "Synthetic Data Generator"])
    info_sheet.append(["Ghi chú", "Số lượng tồn kho theo mã hàng và kho."])

    path = output_dir / "inventory.xlsx"
    workbook.save(str(path))
    normalize_office_zip(path)
    return path


def generate_spreadsheets(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = [
        _generate_sales_workbook(output_dir),
        _generate_expenses_csv(output_dir),
        _generate_inventory_workbook(output_dir),
    ]
    return sorted(paths)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic spreadsheet corpus")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "generated",
    )
    args = parser.parse_args()
    for path in generate_spreadsheets(args.output_dir):
        print(path)


if __name__ == "__main__":
    main()
