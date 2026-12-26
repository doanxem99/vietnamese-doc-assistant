from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field

from core.ingestion.chunking import ChunkInput
from core.ingestion.normalization import (
    DateValue,
    NumberMode,
    clean_number_text,
    decode_csv_bytes,
    normalize_vietnamese_number,
    parse_date_time,
    parse_number_in_mode,
    parse_vietnamese_date,
)

CleanWriter = Callable[[str, pd.DataFrame], str]
_DATE_FORMAT_ORDER = ("dd/mm/yyyy", "yyyy-mm-dd", "dd-mm-yyyy")
_DOT_THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")
_ZERO_PADDED_RE = re.compile(r"0\d+")


class SheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: list[str]
    dtypes: dict[str, str]
    row_count: int
    sample_rows: list[dict[str, Any]]
    detected_problems: list[str] = Field(default_factory=list)
    clean_csv_path: str | None = None
    table_csv_path: str | None = None
    cleaned_dtypes: dict[str, str] = Field(default_factory=dict)
    cleaning_preview: dict[str, list[str]] = Field(default_factory=dict)


class SpreadsheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    sheets: list[SheetProfile]


def _cell_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or None


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _is_typed_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    return isinstance(value, (int, float, Decimal, np.number))


def _is_typed_date(value: Any) -> bool:
    return isinstance(value, (pd.Timestamp, datetime, date)) and not isinstance(value, bool)


def _format_clean_cell(value: Any) -> str:
    if isinstance(value, pd.Timestamp):
        value = value.to_pydatetime()
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _date_format_label(text: str) -> str | None:
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", text):
        return "dd/mm/yyyy"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return "yyyy-mm-dd"
    if re.fullmatch(r"\d{1,2}-\d{1,2}-\d{4}", text):
        return "dd-mm-yyyy"
    return None


def _unreadable_problem(column: str, unreadable: list[str]) -> str:
    examples: list[str] = []
    for value in unreadable:
        if value not in examples:
            examples.append(value)
        if len(examples) == 3:
            break
    rendered = ", ".join(repr(value) for value in examples)
    return f"Cột {column} có {len(unreadable)} ô không đọc được: {rendered}"


def _choose_number_mode(
    texts: list[str],
    parsed: dict[NumberMode, list[int | float | None]],
) -> NumberMode | None:
    total = len(texts)
    viable: list[NumberMode] = [
        mode
        for mode in ("vi", "en")
        if sum(value is not None for value in parsed[mode]) / total >= 0.95
    ]
    if not viable:
        return None
    if len(viable) == 1:
        return viable[0]
    separators: set[str] = set()
    for text in texts:
        cleaned = clean_number_text(text)
        separators.update(char for char in cleaned if char in ".,")
    if separators == {"."}:
        return "vi"
    if separators == {","}:
        return "en"
    return "vi"


def _differs_from_pandas(
    texts: list[str],
    parsed: list[int | float | None],
) -> bool:
    plain = pd.to_numeric(pd.Series(texts), errors="coerce")
    for index, value in enumerate(parsed):
        if value is None:
            continue
        other = plain.iloc[index]
        if pd.isna(other) or not np.isclose(float(value), float(other), rtol=0.0, atol=0.0):
            return True
    return False


def _clean_column(column: str, series: pd.Series) -> tuple[pd.Series, list[str], list[str]]:
    values = series.tolist()
    nonempty = [value for value in values if not _is_missing(value)]
    if not nonempty:
        return series, [], []
    text_items = [
        (index, value.strip())
        for index, value in enumerate(values)
        if isinstance(value, str) and value.strip()
    ]
    typed_numbers = [value for value in nonempty if _is_typed_number(value)]
    typed_dates = [value for value in nonempty if _is_typed_date(value)]

    if not text_items:
        if typed_dates:
            clean_values = [
                _format_clean_cell(value) if _is_typed_date(value) else value for value in values
            ]
            return pd.Series(clean_values, index=series.index, name=series.name), [], []
        if pd.api.types.is_numeric_dtype(series) or len(typed_numbers) == len(nonempty):
            return series, [], []
        return series, [], []

    total = len(nonempty)
    date_parsed: list[DateValue | None] = []
    text_date_formats: list[str] = []
    text_date_count = 0
    for value in nonempty:
        if _is_typed_date(value):
            date_parsed.append(value.to_pydatetime() if isinstance(value, pd.Timestamp) else value)
            continue
        if isinstance(value, str):
            parsed_date = parse_date_time(value)
            if parsed_date is not None:
                text_date_count += 1
                label = _date_format_label(value)
                if label is not None:
                    text_date_formats.append(label)
            date_parsed.append(parsed_date)
        else:
            date_parsed.append(None)
    if sum(value is not None for value in date_parsed) / total >= 0.95 and (
        typed_dates or text_date_count
    ):
        problems: list[str] = []
        if typed_dates and text_date_count:
            problems.append(f"Cột {column} trộn ngày thật và văn bản ngày")
        else:
            ordered_formats = [fmt for fmt in _DATE_FORMAT_ORDER if fmt in set(text_date_formats)]
            if len(ordered_formats) > 1:
                problems.append(
                    f"Cột {column} có {len(ordered_formats)} định dạng ngày: "
                    f"{', '.join(ordered_formats)}"
                )
            elif ordered_formats:
                problems.append(f"Cột {column} là văn bản ngày định dạng {ordered_formats[0]}")
            elif text_date_count:
                problems.append(f"Cột {column} là văn bản ngày")
        unreadable_dates = [
            value.strip()
            for value in values
            if isinstance(value, str) and value.strip() and parse_date_time(value) is None
        ]
        if unreadable_dates:
            problems.append(_unreadable_problem(column, unreadable_dates))
        date_clean_values: list[Any] = [None] * len(values)
        date_preview: list[str] = []
        for position, (index, value) in enumerate(
            item for item in enumerate(values) if not _is_missing(item[1])
        ):
            parsed_date = date_parsed[position]
            if parsed_date is None:
                continue
            date_clean_values[index] = _format_clean_cell(parsed_date)
            if (
                isinstance(value, str)
                and value.strip() != date_clean_values[index]
                and len(date_preview) < 3
            ):
                date_preview.append(f"{value.strip()} → {date_clean_values[index]}")
        return (
            pd.Series(date_clean_values, index=series.index, name=series.name),
            problems,
            date_preview,
        )

    if any(_ZERO_PADDED_RE.fullmatch(value.strip()) for _, value in text_items):
        return (
            series,
            [f"Cột {column} chứa mã số có số 0 ở đầu; giữ nguyên dạng văn bản"],
            [],
        )

    texts = [value for _, value in text_items]
    parsed_by_mode: dict[NumberMode, list[int | float | None]] = {
        mode: [parse_number_in_mode(text, mode) for text in texts] for mode in ("vi", "en")
    }
    mode = _choose_number_mode(texts, parsed_by_mode)
    if mode is None:
        if typed_numbers:
            parsed_values = parsed_by_mode["vi"]
            unreadable_numbers = [
                text
                for text, parsed_value in zip(texts, parsed_values, strict=True)
                if parsed_value is None
            ]
            problems = (
                [_unreadable_problem(column, unreadable_numbers)] if unreadable_numbers else []
            )
            clean_values = [value if _is_typed_number(value) else None for value in values]
            text_position = 0
            for index, value in enumerate(values):
                if isinstance(value, str) and value.strip():
                    clean_values[index] = parsed_values[text_position]
                    text_position += 1
            return (
                pd.Series(clean_values, index=series.index, name=series.name),
                problems,
                [],
            )
        parsed_any = any(
            value is not None for values in parsed_by_mode.values() for value in values
        )
        if parsed_any:
            return (
                series,
                [f"Cột {column} trộn lẫn định dạng số (hỗn hợp); giữ nguyên dạng văn bản"],
                [],
            )
        return series, [], []

    parsed_values = parsed_by_mode[mode]

    unreadable_numbers = [
        text
        for text, parsed_value in zip(texts, parsed_values, strict=True)
        if parsed_value is None
    ]
    unreadable_problem = (
        _unreadable_problem(column, unreadable_numbers) if unreadable_numbers else None
    )
    differs = _differs_from_pandas(
        texts,
        parsed_values,
    )
    problems = []
    if differs or (typed_numbers and unreadable_problem):
        has_dot_thousands = any(_DOT_THOUSANDS_RE.search(text) for text in texts)
        has_currency_suffix = any(text.casefold().endswith(("d", "vnd", "đ")) for text in texts)
        has_plain_integer = any(text.isdigit() for text in texts)
        if has_dot_thousands and has_currency_suffix:
            problem = f"Cột {column} là văn bản có dấu chấm phân cách hàng nghìn và hậu tố đ"
        elif has_dot_thousands:
            problem = f"Cột {column} là văn bản có dấu chấm phân cách hàng nghìn"
        elif has_currency_suffix:
            problem = f"Cột {column} là văn bản có hậu tố đ"
        elif has_plain_integer:
            problem = f"Cột {column} là văn bản số nguyên"
        else:
            problem = f"Cột {column} là văn bản số"
        problems.append(problem)
    if unreadable_problem is not None:
        problems.append(unreadable_problem)

    clean_values = [value if _is_typed_number(value) else None for value in values]
    text_position = 0
    for index, value in enumerate(values):
        if isinstance(value, str) and value.strip():
            parsed_value = parsed_values[text_position]
            text_position += 1
            clean_values[index] = parsed_value
    preview: list[str] = []
    text_position = 0
    for _index, value in enumerate(values):
        if isinstance(value, str) and value.strip():
            parsed_value = parsed_values[text_position]
            text_position += 1
            if parsed_value is not None:
                after = _format_clean_cell(parsed_value)
                if value.strip() != after and len(preview) < 3:
                    preview.append(f"{value.strip()} → {after}")
    return (
        pd.Series(clean_values, index=series.index, name=series.name),
        problems,
        preview,
    )


def _detect_and_clean(
    dataframe: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str], dict[str, list[str]]]:
    cleaned = dataframe.copy()
    problems: list[str] = []
    preview: dict[str, list[str]] = {}
    for column in dataframe.columns:
        cleaned_column, column_problems, column_preview = _clean_column(
            str(column),
            dataframe[column],
        )
        cleaned[column] = cleaned_column
        problems.extend(column_problems)
        if column_preview:
            preview[str(column)] = column_preview[:3]
    return cleaned, problems, preview


def _total_row_problems(dataframe: pd.DataFrame, sheet_name: str) -> list[str]:
    for row in dataframe.itertuples(index=False, name=None):
        for value in row:
            if isinstance(value, str):
                normalized = unicodedata.normalize("NFC", value).strip().casefold()
                if normalized in {"tổng cộng", "tong cong"} or normalized.startswith("tổng cộng"):
                    return [f"Trang tính {sheet_name} có dòng tổng cộng"]
    return []


def _xlsx_structural_problems(path: Path) -> dict[str, list[str]]:
    problems: dict[str, list[str]] = {}
    try:
        formula_book = load_workbook(path, data_only=False)
        value_book = load_workbook(path, data_only=True)
    except Exception:
        return problems
    try:
        for sheet_name in formula_book.sheetnames:
            sheet_problems: list[str] = []
            formula_sheet = formula_book[sheet_name]
            value_sheet = value_book[sheet_name]
            if formula_sheet.merged_cells.ranges:
                sheet_problems.append(f"Trang tính {sheet_name} có ô gộp")
            has_formula_without_value = False
            for row in formula_sheet.iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        row_index = cell.row
                        column_index = cell.column
                        assert isinstance(row_index, int) and isinstance(column_index, int)
                        cached = value_sheet.cell(row=row_index, column=column_index).value
                        if cached is None:
                            has_formula_without_value = True
                            break
                if has_formula_without_value:
                    break
            if has_formula_without_value:
                sheet_problems.append(f"Trang tính {sheet_name} có công thức chưa có giá trị lưu")
            problems[sheet_name] = sheet_problems
    finally:
        formula_book.close()
        value_book.close()
    return problems


def _profile_dataframe(
    name: str,
    dataframe: pd.DataFrame,
    *,
    raw_writer: CleanWriter | None = None,
    clean_writer: CleanWriter | None = None,
    structural_problems: list[str] | None = None,
) -> SheetProfile:
    cleaned, detected_problems, preview = _detect_and_clean(dataframe)
    table_csv_path = raw_writer(name, dataframe) if raw_writer is not None else None
    clean_csv_path = clean_writer(name, cleaned) if clean_writer is not None else None
    columns = [str(column) for column in dataframe.columns]
    dtypes = {str(column): str(dtype) for column, dtype in dataframe.dtypes.items()}
    cleaned_dtypes = {str(column): str(dtype) for column, dtype in cleaned.dtypes.items()}
    raw_samples: Any = json.loads(
        dataframe.head(5).to_json(orient="records", date_format="iso", force_ascii=False)
    )
    sample_rows = [dict(row) for row in raw_samples]
    problems = [*(structural_problems or []), *_total_row_problems(dataframe, name)]
    problems.extend(detected_problems)
    return SheetProfile(
        name=name,
        columns=columns,
        dtypes=dtypes,
        row_count=len(dataframe),
        sample_rows=sample_rows,
        detected_problems=problems,
        clean_csv_path=clean_csv_path,
        table_csv_path=table_csv_path,
        cleaned_dtypes=cleaned_dtypes,
        cleaning_preview=preview,
    )


def _filled_count(row: list[str]) -> int:
    return sum(1 for cell in row if cell.strip())


def _detect_csv_rows(text: str) -> tuple[str, list[list[str]]]:
    best: tuple[tuple[int, int], str] | None = None
    for delimiter in (",", ";", "\t"):
        sample: list[list[str]] = []
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            if any(cell.strip() for cell in row):
                sample.append(row)
            if len(sample) >= 20:
                break
        if not sample:
            continue
        widths = Counter(len(row) for row in sample if len(row) > 1)
        if not widths:
            continue
        width, count = max(widths.items(), key=lambda item: (item[1], item[0]))
        score = (count, width)
        if best is None or score > best[0]:
            best = (score, delimiter)
    delimiter = best[1] if best is not None else ","
    rows: list[list[str]] = []
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        if any(cell.strip() for cell in row):
            rows.append(row)
    return delimiter, rows


def _read_csv(path: Path) -> pd.DataFrame:
    text = decode_csv_bytes(path.read_bytes())
    _, rows = _detect_csv_rows(text)
    if not rows:
        return pd.DataFrame()
    first_rows = rows[:20]
    fullest = max(_filled_count(row) for row in first_rows)
    header_index = 0
    for index, row in enumerate(first_rows):
        if _filled_count(row) * 5 >= fullest * 4:
            header_index = index
            break
    raw_header = rows[header_index]
    columns = [cell.strip() or f"Unnamed: {index}" for index, cell in enumerate(raw_header)]
    width = len(columns)
    data_rows: list[list[str]] = []
    for row in rows[header_index + 1 :]:
        padded = list(row[:width])
        padded.extend([""] * (width - len(padded)))
        data_rows.append(padded)
    return pd.DataFrame(data_rows, columns=columns, dtype=object)


def _read_excel_sheet(workbook: pd.ExcelFile, sheet_name: str) -> pd.DataFrame:
    raw = pd.read_excel(workbook, sheet_name=sheet_name, header=None)
    if raw.empty:
        return raw
    candidate = raw.iloc[:5]
    filled = candidate.notna().sum(axis=1).tolist()
    max_filled = max(filled) if filled else 0
    header_index = 0
    for index, count in enumerate(filled):
        if max_filled < 2:
            header_index = index
            break
        if count * 5 >= max_filled * 4 and count >= 2:
            header_index = index
            break
    columns = [
        str(value).strip() if not pd.isna(value) and str(value).strip() else f"Unnamed: {i}"
        for i, value in enumerate(raw.iloc[header_index].tolist())
    ]
    data = raw.iloc[header_index + 1 :].reset_index(drop=True)
    data.columns = columns
    return data


def read_spreadsheet_sheets(path: Path, file_type: str) -> list[tuple[str, pd.DataFrame]]:
    if file_type == "xlsx":
        with pd.ExcelFile(path) as workbook:
            return [
                (str(sheet_name), _read_excel_sheet(workbook, str(sheet_name)))
                for sheet_name in workbook.sheet_names
            ]
    if file_type == "csv":
        return [("CSV", _read_csv(path))]
    raise ValueError(f"Unsupported spreadsheet file type: {file_type}")


def profile_spreadsheet(
    path: Path,
    file_type: str,
    *,
    raw_writer: CleanWriter | None = None,
    clean_writer: CleanWriter | None = None,
) -> SpreadsheetProfile:
    if file_type == "xlsx":
        structural = _xlsx_structural_problems(path)
        with pd.ExcelFile(path) as workbook:
            sheets = [
                _profile_dataframe(
                    str(sheet_name),
                    _read_excel_sheet(workbook, str(sheet_name)),
                    raw_writer=raw_writer,
                    clean_writer=clean_writer,
                    structural_problems=structural.get(str(sheet_name), []),
                )
                for sheet_name in workbook.sheet_names
            ]
        return SpreadsheetProfile(sheets=sheets)
    if file_type == "csv":
        return SpreadsheetProfile(
            sheets=[
                _profile_dataframe(
                    "CSV",
                    _read_csv(path),
                    raw_writer=raw_writer,
                    clean_writer=clean_writer,
                )
            ]
        )
    raise ValueError(f"Unsupported spreadsheet file type: {file_type}")


def profile_summary_chunks(profile: SpreadsheetProfile) -> list[ChunkInput]:
    chunks: list[ChunkInput] = []
    for index, sheet in enumerate(profile.sheets):
        content = (
            f"Bảng tính {sheet.name}: {sheet.row_count} dòng; các cột: {', '.join(sheet.columns)}."
        )
        chunks.append(
            ChunkInput(
                page_number=None,
                section=sheet.name,
                chunk_index=index,
                content=content,
                needs_ocr=False,
            )
        )
    return chunks


__all__ = [
    "CleanWriter",
    "SheetProfile",
    "SpreadsheetProfile",
    "normalize_vietnamese_number",
    "parse_vietnamese_date",
    "profile_spreadsheet",
    "profile_summary_chunks",
    "read_spreadsheet_sheets",
]
