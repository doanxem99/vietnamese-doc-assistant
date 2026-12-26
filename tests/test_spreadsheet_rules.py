from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from core.ingestion.profiling import SpreadsheetProfile, profile_spreadsheet


def _write_csv(path: Path, rows: list[str], *, encoding: str = "utf-8") -> None:
    path.write_bytes(("\n".join(rows) + "\n").encode(encoding))


def _profile(
    path: Path,
    file_type: str,
    tmp_path: Path,
    *,
    raw_file: Path | None = None,
    clean_file: Path | None = None,
) -> SpreadsheetProfile:
    def raw_writer(name: str, frame: pd.DataFrame) -> str:
        target = raw_file or tmp_path / f"raw_{name}.csv"
        frame.to_csv(target, index=False)
        return str(target)

    def clean_writer(name: str, frame: pd.DataFrame) -> str:
        target = clean_file or tmp_path / f"clean_{name}.csv"
        frame.to_csv(target, index=False, date_format="%Y-%m-%d %H:%M:%S")
        return str(target)

    return profile_spreadsheet(
        path,
        file_type,
        raw_writer=raw_writer,
        clean_writer=clean_writer,
    )


def test_vietnamese_thousands_column_is_cleaned_and_flagged(tmp_path: Path) -> None:
    source = tmp_path / "thousands.csv"
    _write_csv(source, ["Số tiền", "850.000", "15.000", "120.000"])
    clean_file = tmp_path / "clean.csv"
    profile = _profile(source, "csv", tmp_path, clean_file=clean_file)
    sheet = profile.sheets[0]

    assert sheet.detected_problems
    assert sheet.cleaning_preview["Số tiền"]
    assert len(sheet.cleaning_preview["Số tiền"]) <= 3
    clean = pd.read_csv(clean_file)
    assert clean["Số tiền"].tolist() == [850000, 15000, 120000]
    assert int(clean["Số tiền"].sum()) == 985000


def test_english_decimals_are_not_flagged_or_misread(tmp_path: Path) -> None:
    source = tmp_path / "decimals.csv"
    _write_csv(source, ["Giá trị", "12.5", "3.75", "", "20.0"])
    clean_file = tmp_path / "clean.csv"
    sheet = _profile(source, "csv", tmp_path, clean_file=clean_file).sheets[0]

    assert sheet.detected_problems == []
    clean = pd.read_csv(clean_file)
    assert clean["Giá trị"].dropna().tolist() == [12.5, 3.75, 20.0]


def test_xlsx_real_numbers_with_one_text_cell_keep_value(tmp_path: Path) -> None:
    source = tmp_path / "numbers.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Bang"
    sheet.append(["Giá trị"])
    sheet.append([12.5])
    sheet.append([20.0])
    sheet.append(["không rõ"])
    workbook.save(source)
    clean_file = tmp_path / "clean.csv"
    result = _profile(source, "xlsx", tmp_path, clean_file=clean_file).sheets[0]

    assert any("không rõ" in p for p in result.detected_problems)
    clean = pd.read_csv(clean_file)
    assert clean.loc[0, "Giá trị"] == 12.5


def test_thousands_commas_flag_and_clean(tmp_path: Path) -> None:
    source = tmp_path / "commas.csv"
    _write_csv(source, ["Số tiền", '"1,200"', '"15,000"'])
    clean_file = tmp_path / "clean.csv"
    sheet = _profile(source, "csv", tmp_path, clean_file=clean_file).sheets[0]

    assert sheet.detected_problems
    clean = pd.read_csv(clean_file)
    assert clean["Số tiền"].tolist() == [1200, 15000]


def test_small_decimals_and_vietnamese_decimal_mix(tmp_path: Path) -> None:
    source = tmp_path / "small.csv"
    _write_csv(source, ["Giá trị", '"0.125"', '"2.5"'])
    clean_file = tmp_path / "clean_small.csv"
    _profile(source, "csv", tmp_path, clean_file=clean_file)
    assert pd.read_csv(clean_file)["Giá trị"].tolist() == [0.125, 2.5]

    source2 = tmp_path / "vi.csv"
    _write_csv(source2, ["Giá trị", '"12,5"', '"1.200,75"'])
    clean_file2 = tmp_path / "clean_vi.csv"
    _profile(source2, "csv", tmp_path, clean_file=clean_file2)
    assert pd.read_csv(clean_file2)["Giá trị"].tolist() == [12.5, 1200.75]


def test_mixed_decimal_styles_stay_text_and_are_flagged(tmp_path: Path) -> None:
    source = tmp_path / "mixed.csv"
    _write_csv(source, ["Giá trị", '"12.5"', '"1.200.000"'])
    clean_file = tmp_path / "clean.csv"
    sheet = _profile(source, "csv", tmp_path, clean_file=clean_file).sheets[0]

    assert any("hỗn hợp" in p.lower() for p in sheet.detected_problems)
    clean = pd.read_csv(clean_file)
    assert clean["Giá trị"].tolist() == ["12.5", "1.200.000"]


def test_zero_padded_codes_stay_text(tmp_path: Path) -> None:
    source = tmp_path / "codes.csv"
    _write_csv(source, ["Mã", "0912345678", "001"])
    clean_file = tmp_path / "clean.csv"
    sheet = _profile(source, "csv", tmp_path, clean_file=clean_file).sheets[0]

    assert sheet.detected_problems
    assert pd.read_csv(clean_file, dtype=str)["Mã"].tolist() == ["0912345678", "001"]


@pytest.mark.parametrize("separator", [";", "\t"])
def test_csv_separator_and_title_header_detection(tmp_path: Path, separator: str) -> None:
    source = tmp_path / "sep.csv"
    _write_csv(
        source,
        [
            "Báo cáo chi phí",
            "",
            f"Ngày{separator}Số tiền",
            f"01/07/2026{separator}1.250.000",
        ],
    )
    sheet = _profile(source, "csv", tmp_path).sheets[0]

    assert sheet.columns == ["Ngày", "Số tiền"]
    assert sheet.row_count == 1


def test_xlsx_title_rows_and_structural_problems(tmp_path: Path) -> None:
    source = tmp_path / "messy.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Bang"
    sheet.append(["Báo cáo"])
    sheet.append(["Ngày", "Số tiền", "Ghi chú"])
    sheet.append([datetime(2026, 7, 1, 14, 30), "=B4*2", "Tổng cộng"])
    sheet.append([datetime(2026, 7, 2), 1000, None])
    sheet.merge_cells("A5:A6")
    workbook.save(source)
    clean_file = tmp_path / "clean.csv"
    result = _profile(source, "xlsx", tmp_path, clean_file=clean_file).sheets[0]

    problems = " ".join(result.detected_problems).lower()
    assert result.columns == ["Ngày", "Số tiền", "Ghi chú"]
    assert "tổng cộng" in problems
    assert "gộp" in problems or "merge" in problems
    assert "công thức" in problems
    assert "14:30" in clean_file.read_text(encoding="utf-8")


def test_csv_encodings_decode(tmp_path: Path) -> None:
    utf16 = tmp_path / "utf16.csv"
    utf16.write_bytes("Ngày,Số tiền\n01/07/2026,1.000\n".encode("utf-16"))
    sheet = _profile(utf16, "csv", tmp_path).sheets[0]
    assert sheet.columns == ["Ngày", "Số tiền"]

    win1258 = tmp_path / "win1258.csv"
    win1258.write_bytes(b"Ng\xe0y,Gia tri\n01/07/2026,1.000\n")
    sheet = _profile(win1258, "csv", tmp_path).sheets[0]
    assert sheet.columns == ["Ngày", "Gia tri"]


def test_raw_and_clean_table_csv_paths_are_stored(tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    _write_csv(source, ["Ngày,Số tiền", "01/07/2026,1.000"])
    raw_file = tmp_path / "raw_table.csv"
    clean_file = tmp_path / "clean_table.csv"
    sheet = _profile(source, "csv", tmp_path, raw_file=raw_file, clean_file=clean_file).sheets[0]

    assert sheet.table_csv_path == str(raw_file)
    assert sheet.clean_csv_path == str(clean_file)
    assert raw_file.read_text(encoding="utf-8").startswith("Ngày,Số tiền")


def test_clean_csv_preserves_date_time_values(tmp_path: Path) -> None:
    source = tmp_path / "times.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Bang"
    sheet.append(["Thời điểm", "Giá trị"])
    sheet.append([datetime(2026, 7, 1, 14, 30), 1.5])
    sheet.append([datetime(2026, 7, 2, 9, 0), 2.5])
    workbook.save(source)
    clean_file = tmp_path / "clean.csv"
    _profile(source, "xlsx", tmp_path, clean_file=clean_file)
    values = pd.read_csv(clean_file, dtype=str)["Thời điểm"].tolist()
    assert values == ["2026-07-01 14:30:00", "2026-07-02 09:00:00"]
