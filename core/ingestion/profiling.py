from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict

from core.ingestion.chunking import ChunkInput


class SheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: list[str]
    dtypes: dict[str, str]
    row_count: int
    sample_rows: list[dict[str, Any]]


class SpreadsheetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    sheets: list[SheetProfile]


def _profile_dataframe(name: str, dataframe: pd.DataFrame) -> SheetProfile:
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
    return pd.read_csv(path, header=_detect_header_row(raw))


def profile_spreadsheet(path: Path, file_type: str) -> SpreadsheetProfile:
    if file_type == "xlsx":
        with pd.ExcelFile(path) as workbook:
            sheets = [
                _profile_dataframe(str(sheet_name), _read_excel_sheet(path, str(sheet_name)))
                for sheet_name in workbook.sheet_names
            ]
        return SpreadsheetProfile(sheets=sheets)
    if file_type == "csv":
        return SpreadsheetProfile(sheets=[_profile_dataframe("CSV", _read_csv(path))])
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
