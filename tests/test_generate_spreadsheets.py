import csv
import re
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from evals.data.catalog import CUSTOMERS, PRODUCTS
from evals.data.generate_spreadsheets import generate_spreadsheets


@pytest.fixture(scope="module")
def generated_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("synthetic_spreadsheets")
    generate_spreadsheets(output_dir)
    return output_dir


def test_generates_expected_spreadsheet_files(generated_dir: Path) -> None:
    expected = {"sales_2026.xlsx", "expenses_2026.csv", "inventory.xlsx"}

    actual = {path.name for path in generated_dir.iterdir() if path.is_file()}

    assert actual == expected
    assert all((generated_dir / name).stat().st_size > 0 for name in expected)


def test_sales_workbook_has_two_sheets_and_3000_order_lines(generated_dir: Path) -> None:
    path = generated_dir / "sales_2026.xlsx"
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        assert workbook.sheetnames == ["Đơn hàng", "Khách hàng"]
        customer_sheet = workbook["Khách hàng"]
        customer_rows = list(customer_sheet.iter_rows(values_only=True))
        assert "synthetic" in str(customer_rows[0]).lower()
        assert [row[0] for row in customer_rows[2:]] == [customer.code for customer in CUSTOMERS]
    finally:
        workbook.close()

    orders = pd.read_excel(path, sheet_name="Đơn hàng")
    assert list(orders.columns) == ["Ngày đặt", "Khách hàng", "Mã hàng", "Số lượng", "Đơn giá"]
    assert len(orders) == 3000
    assert set(orders["Khách hàng"]) == {customer.name for customer in CUSTOMERS}
    assert set(orders["Mã hàng"]) == {product.code for product in PRODUCTS}
    assert (orders["Số lượng"] > 0).all()
    assert (orders["Đơn giá"] > 0).all()
    dates = pd.to_datetime(orders["Ngày đặt"])
    assert dates.dt.year.eq(2026).all()


def test_expenses_csv_has_600_rows_with_mixed_formats_and_synthetic_label(
    generated_dir: Path,
) -> None:
    path = generated_dir / "expenses_2026.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 600
    assert list(rows[0].keys()) == [
        "Ngày",
        "Loại chi phí",
        "Mô tả",
        "Số tiền",
        "Người duyệt",
        "Nguồn dữ liệu",
    ]
    assert all("synthetic" in row["Nguồn dữ liệu"].lower() for row in rows)

    dates = {row["Ngày"] for row in rows}
    assert any(re.fullmatch(r"\d{2}/\d{2}/\d{4}", value) for value in dates)
    assert any(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in dates)
    assert any(re.fullmatch(r"\d{2}-\d{2}-\d{4}", value) for value in dates)

    amounts = {row["Số tiền"] for row in rows}
    assert any(re.fullmatch(r"\d{1,3}(\.\d{3})+", value) for value in amounts)
    assert any(re.fullmatch(r"\d{1,3}(\.\d{3})+ đ", value) for value in amounts)
    assert any(re.fullmatch(r"\d+", value) for value in amounts)


def test_inventory_workbook_has_stock_by_product_and_warehouse(
    generated_dir: Path,
) -> None:
    path = generated_dir / "inventory.xlsx"
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        assert workbook.sheetnames == ["Tồn kho", "Thông tin"]
        info_rows = list(workbook["Thông tin"].iter_rows(values_only=True))
        assert "synthetic" in str(info_rows[0]).lower()
    finally:
        workbook.close()

    inventory = pd.read_excel(path, sheet_name="Tồn kho")
    assert list(inventory.columns) == ["Mã hàng", "Tên hàng", "Kho", "Số lượng tồn", "Đơn vị"]
    assert len(inventory) == len(PRODUCTS) * 3
    assert set(inventory["Mã hàng"]) == {product.code for product in PRODUCTS}
    assert set(inventory["Kho"]) == {"Kho Đà Nẵng", "Kho Hà Nội", "Kho Hồ Chí Minh"}
    assert (inventory["Số lượng tồn"] >= 0).all()


def test_spreadsheet_generation_is_byte_reproducible(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"

    generate_spreadsheets(first)
    generate_spreadsheets(second)

    for path in sorted(first.iterdir()):
        assert path.read_bytes() == (second / path.name).read_bytes(), path.name
