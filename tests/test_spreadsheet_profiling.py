from pathlib import Path

import pytest

from core.ingestion.profiling import profile_spreadsheet, profile_summary_chunks
from evals.data.generate_spreadsheets import generate_spreadsheets


@pytest.fixture(scope="module")
def spreadsheets_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("ingestion_spreadsheets")
    generate_spreadsheets(output_dir)
    return output_dir


def test_profile_sales_workbook_has_sheets_columns_rows_and_samples(spreadsheets_dir: Path) -> None:
    profile = profile_spreadsheet(spreadsheets_dir / "sales_2026.xlsx", "xlsx")

    assert [sheet.name for sheet in profile.sheets] == ["Đơn hàng", "Khách hàng"]
    orders = profile.sheets[0]
    assert orders.columns == ["Ngày đặt", "Khách hàng", "Mã hàng", "Số lượng", "Đơn giá"]
    assert orders.row_count == 3000
    assert len(orders.sample_rows) == 5
    assert set(orders.dtypes) == set(orders.columns)
    assert profile.sheets[1].row_count == 3


def test_profile_expenses_csv_and_inventory_workbook(spreadsheets_dir: Path) -> None:
    expenses = profile_spreadsheet(spreadsheets_dir / "expenses_2026.csv", "csv")
    assert len(expenses.sheets) == 1
    assert expenses.sheets[0].name == "CSV"
    assert expenses.sheets[0].row_count == 600
    assert expenses.sheets[0].columns[0] == "Ngày"

    inventory = profile_spreadsheet(spreadsheets_dir / "inventory.xlsx", "xlsx")
    assert [sheet.name for sheet in inventory.sheets] == ["Tồn kho", "Thông tin"]
    assert inventory.sheets[0].row_count == 240


def test_profile_expenses_detects_mixed_date_and_amount_formats(spreadsheets_dir: Path) -> None:
    expenses = profile_spreadsheet(spreadsheets_dir / "expenses_2026.csv", "csv")

    problems = expenses.sheets[0].detected_problems
    assert "Cột Ngày có 3 định dạng ngày: dd/mm/yyyy, yyyy-mm-dd, dd-mm-yyyy" in problems
    assert "Cột Số tiền là văn bản có dấu chấm phân cách hàng nghìn và hậu tố đ" in problems
    assert expenses.sheets[0].clean_csv_path is None


def test_profile_summary_chunks_are_searchable_and_page_less(spreadsheets_dir: Path) -> None:
    profile = profile_spreadsheet(spreadsheets_dir / "sales_2026.xlsx", "xlsx")

    chunks = profile_summary_chunks(profile)

    assert len(chunks) == 2
    assert all(chunk.page_number is None for chunk in chunks)
    assert all(chunk.needs_ocr is False for chunk in chunks)
    assert "Đơn hàng" in chunks[0].content
    assert "3000" in chunks[0].content
    assert "Khách hàng" in chunks[1].content
    assert [chunk.chunk_index for chunk in chunks] == [0, 1]


def test_profile_spreadsheet_rejects_unknown_type(spreadsheets_dir: Path) -> None:
    with pytest.raises(ValueError):
        profile_spreadsheet(spreadsheets_dir / "sales_2026.xlsx", "pdf")
