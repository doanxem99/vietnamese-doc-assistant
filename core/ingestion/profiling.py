from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from core.ingestion.chunking import ChunkInput
from core.ingestion.normalization import normalize_vietnamese_number, parse_vietnamese_date

CleanWriter = Callable[[str, pd.DataFrame], str]
_DATE_FORMAT_ORDER = ("dd/mm/yyyy", "yyyy-mm-dd", "dd-mm-yyyy")
_DOT_THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")


class SheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: list[str]
    dtypes: dict[str, str]
    row_count: int
    sample_rows: list[dict[str, Any]]
    detected_problems: list[str] = Field(default_factory=list)
    clean_csv_path: str | None = None


class SpreadsheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    sheets: list[SheetProfile]


def _cell_text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    text = value.strip() if isinstance(value, str) else str(value).strip()
    return text or None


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


def _clean_column(column: str, series: pd.Series) -> tuple[pd.Series, list[str]]:
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return series, []
    values = series.tolist()
    text_items: list[tuple[int, str]] = []
    for index, value in enumerate(values):
        text = _cell_text(value)
        if text is not None:
            text_items.append((index, text))
    if not text_items:
        return series, []
    total = len(text_items)

    parsed_dates: list[tuple[int, date]] = []
    date_formats: set[str] = set()
    unreadable_dates: list[str] = []
    for index, text in text_items:
        try:
            parsed_date = parse_vietnamese_date(text)
        except ValueError:
            unreadable_dates.append(text)
            continue
        label = _date_format_label(text)
        if label is not None:
            date_formats.add(label)
        parsed_dates.append((index, parsed_date))
    if len(parsed_dates) / total >= 0.95:
        ordered_formats = [fmt for fmt in _DATE_FORMAT_ORDER if fmt in date_formats]
        if len(ordered_formats) > 1:
            problem = (
                f"Cột {column} có {len(ordered_formats)} định dạng ngày: "
                f"{', '.join(ordered_formats)}"
            )
        elif ordered_formats:
            problem = f"Cột {column} là văn bản ngày định dạng {ordered_formats[0]}"
        else:
            problem = f"Cột {column} là văn bản ngày"
        problems = [problem]
        if unreadable_dates:
            problems.append(_unreadable_problem(column, unreadable_dates))
        clean_values: list[Any] = [None] * len(values)
        for index, parsed_date in parsed_dates:
            clean_values[index] = parsed_date.isoformat()
        return pd.Series(clean_values, index=series.index, name=series.name), problems

    parsed_numbers: list[tuple[int, int | float]] = []
    has_dot_thousands = False
    has_currency_suffix = False
    has_plain_integer = False
    zero_padded = False
    unreadable_numbers: list[str] = []
    for index, text in text_items:
        if re.fullmatch(r"0\d+", text):
            zero_padded = True
        try:
            parsed_number = normalize_vietnamese_number(text)
        except ValueError:
            unreadable_numbers.append(text)
            continue
        parsed_numbers.append((index, parsed_number))
        if _DOT_THOUSANDS_RE.search(text):
            has_dot_thousands = True
        if text.endswith(("đ", "Đ", "VNĐ", "VND", "vnđ", "vnd")):
            has_currency_suffix = True
        if text.isdigit():
            has_plain_integer = True
    if len(parsed_numbers) / total >= 0.95 and not zero_padded:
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
        problems = [problem]
        if unreadable_numbers:
            problems.append(_unreadable_problem(column, unreadable_numbers))
        clean_values = [None] * len(values)
        for index, parsed_number in parsed_numbers:
            clean_values[index] = parsed_number
        return pd.Series(clean_values, index=series.index, name=series.name), problems

    return series, []


def _detect_and_clean(dataframe: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    cleaned = dataframe.copy()
    problems: list[str] = []
    for column in dataframe.columns:
        cleaned[column], column_problems = _clean_column(str(column), dataframe[column])
        problems.extend(column_problems)
    return cleaned, problems


def _profile_dataframe(
    name: str,
    dataframe: pd.DataFrame,
    *,
    clean_writer: CleanWriter | None = None,
) -> SheetProfile:
    cleaned, detected_problems = _detect_and_clean(dataframe)
    clean_csv_path = clean_writer(name, cleaned) if clean_writer is not None else None
    columns = [str(column) for column in dataframe.columns]
    dtypes = {str(column): str(dtype) for column, dtype in dataframe.dtypes.items()}
    raw_samples: Any = json.loads(
        dataframe.head(5).to_json(orient="records", date_format="iso", force_ascii=False)
    )
    sample_rows = [dict(row) for row in raw_samples]
    return SheetProfile(
        name=name,
        columns=columns,
        dtypes=dtypes,
        row_count=len(dataframe),
        sample_rows=sample_rows,
        detected_problems=detected_problems,
        clean_csv_path=clean_csv_path,
    )


def _detect_header_row(raw: pd.DataFrame) -> int:
    for index in range(min(len(raw), 5)):
        if len(raw.iloc[index].dropna()) >= 2:
            return index
    return 0


def _read_excel_sheet(path: Path, sheet_name: str) -> pd.DataFrame:
    raw = pd.read_excel(path, sheet_name=sheet_name, header=None)
    return pd.read_excel(path, sheet_name=sheet_name, header=_detect_header_row(raw))


def _read_csv(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, header=None)
    return pd.read_csv(path, header=_detect_header_row(raw), keep_default_na=False)


def profile_spreadsheet(
    path: Path,
    file_type: str,
    *,
    clean_writer: CleanWriter | None = None,
) -> SpreadsheetProfile:
    if file_type == "xlsx":
        with pd.ExcelFile(path) as workbook:
            sheets = [
                _profile_dataframe(
                    str(sheet_name),
                    _read_excel_sheet(path, str(sheet_name)),
                    clean_writer=clean_writer,
                )
                for sheet_name in workbook.sheet_names
            ]
        return SpreadsheetProfile(sheets=sheets)
    if file_type == "csv":
        return SpreadsheetProfile(
            sheets=[_profile_dataframe("CSV", _read_csv(path), clean_writer=clean_writer)]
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
