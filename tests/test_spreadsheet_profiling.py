from pathlib import Path

import pandas as pd
import pytest

from core.ingestion.profiling import CleanWriter, profile_spreadsheet, profile_summary_chunks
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


def _clean_writer(target: Path) -> CleanWriter:
    def write(sheet_name: str, dataframe: pd.DataFrame) -> str:
        del sheet_name
        dataframe.to_csv(target, index=False)
        return str(target)

    return write


def test_clean_copy_preserves_decimal_values(tmp_path: Path) -> None:
    source = tmp_path / "decimals.csv"
    source.write_text('Mã,Giá trị\nA,"12,5"\nB,"1.200,75"\n', encoding="utf-8")
    clean_file = tmp_path / "clean_decimals.csv"

    profile = profile_spreadsheet(source, "csv", clean_writer=_clean_writer(clean_file))

    assert profile.sheets[0].clean_csv_path == str(clean_file)
    clean = pd.read_csv(clean_file)
    assert pd.api.types.is_numeric_dtype(clean["Giá trị"])
    assert clean["Giá trị"].tolist() == [12.5, 1200.75]


def test_clean_copy_empties_unreadable_numeric_cells(tmp_path: Path) -> None:
    source = tmp_path / "unreadable_numbers.csv"
    rows = ["Mã,Số tiền"]
    rows.extend(f"R{index},{index * 1000}" for index in range(96))
    rows.extend(
        [
            "R96,N/A",
            "R97,chưa rõ",
            "R98,???",
            "R99,không rõ",
        ]
    )
    source.write_text("\n".join(rows) + "\n", encoding="utf-8")
    clean_file = tmp_path / "clean_numbers.csv"

    profile = profile_spreadsheet(source, "csv", clean_writer=_clean_writer(clean_file))

    problems = profile.sheets[0].detected_problems
    assert "Cột Số tiền có 4 ô không đọc được: 'N/A', 'chưa rõ', '???'" in problems
    clean = pd.read_csv(clean_file)
    assert pd.api.types.is_numeric_dtype(clean["Số tiền"])
    assert int(clean["Số tiền"].isna().sum()) == 4
    assert clean["Số tiền"].sum() == sum(index * 1000 for index in range(96))


def test_clean_copy_empties_unreadable_date_cells(tmp_path: Path) -> None:
    source = tmp_path / "unreadable_dates.csv"
    rows = ["Ngày,Giá trị"]
    rows.extend(f"{index + 1:02d}/01/2026,{index}" for index in range(24))
    rows.append("chưa rõ,24")
    source.write_text("\n".join(rows) + "\n", encoding="utf-8")
    clean_file = tmp_path / "clean_dates.csv"

    profile = profile_spreadsheet(source, "csv", clean_writer=_clean_writer(clean_file))

    problems = profile.sheets[0].detected_problems
    assert "Cột Ngày có 1 ô không đọc được: 'chưa rõ'" in problems
    clean = pd.read_csv(clean_file)
    assert int(clean["Ngày"].isna().sum()) == 1
    assert clean["Ngày"].dropna().str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()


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
