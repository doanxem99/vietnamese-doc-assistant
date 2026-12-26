from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from core.llm import Embedder
from core.models import FileRecord
from core.repository import FILE_COLUMNS, get_file
from core.retrieval.hybrid import HybridRetriever, RetrievedChunk

MAX_DATAFRAME_ROWS = 10
MAX_READ_PAGES_CHARS = 12000
READ_PAGES_TRUNCATION_NOTE = "\n\n[Còn nội dung tiếp theo. Hãy gọi read_pages cho phần còn lại.]"


class ToolError(RuntimeError):
    """Raised when a retrieval tool cannot complete its request."""


class SheetInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: list[str]


class FileInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    file_id: UUID
    name: str
    file_type: str
    page_count: int | None
    sheets: list[SheetInfo]
    status: str


class PageText(BaseModel):
    model_config = ConfigDict(frozen=True)

    file_id: UUID
    file_name: str
    page_number: int
    text: str
    needs_ocr: bool = False
    passage_ids: list[UUID] = Field(default_factory=list)


class TableDescription(BaseModel):
    model_config = ConfigDict(frozen=True)

    file_id: UUID
    file_name: str
    sheet: str
    columns: list[str]
    types: dict[str, str]
    row_count: int
    sample_rows: list[dict[str, Any]]
    detected_problems: list[str]


def _as_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(value)


def _resolve_file(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
    file: str,
) -> FileRecord:
    workspace_uuid = _as_uuid(workspace_id)
    try:
        file_uuid = UUID(file)
    except ValueError:
        file_uuid = None
    if file_uuid is not None:
        record = get_file(conn, workspace_id=workspace_uuid, file_id=file_uuid)
        if record is not None and record.status == "ready":
            return record
        raise ToolError(f"Không tìm thấy tệp: {file}")
    row = conn.execute(
        f"SELECT {FILE_COLUMNS} FROM files "
        "WHERE workspace_id = %s AND original_name = %s AND status = 'ready' "
        "ORDER BY created_at DESC, id DESC LIMIT 1",
        (workspace_uuid, file),
    ).fetchone()
    if row is None:
        raise ToolError(f"Không tìm thấy tệp: {file}")
    return FileRecord.model_validate(row)


def _parse_profile(raw_profile: Any) -> dict[str, Any] | None:
    if raw_profile is None:
        return None
    if isinstance(raw_profile, str):
        parsed: Any = json.loads(raw_profile)
    else:
        parsed = raw_profile
    return parsed if isinstance(parsed, dict) else None


def list_files(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
) -> list[FileInfo]:
    rows = conn.execute(
        """
        SELECT f.id, f.original_name, f.file_type, f.profile, f.status,
               (SELECT MAX(c.page_number)
                FROM chunks c
                WHERE c.file_id = f.id AND c.workspace_id = f.workspace_id) AS max_page
        FROM files f
        WHERE f.workspace_id = %s
        ORDER BY f.created_at, f.id
        """,
        (_as_uuid(workspace_id),),
    ).fetchall()
    files: list[FileInfo] = []
    for row in rows:
        file_type = str(row["file_type"])
        max_page = row["max_page"]
        page_count: int | None
        if file_type in {"pdf", "docx"}:
            page_count = int(max_page) if max_page is not None else 0
        else:
            page_count = None
        sheets: list[SheetInfo] = []
        profile = _parse_profile(row["profile"])
        if profile is not None:
            raw_sheets = profile.get("sheets", [])
            if isinstance(raw_sheets, list):
                for sheet in raw_sheets:
                    if not isinstance(sheet, dict):
                        continue
                    raw_columns = sheet.get("columns", [])
                    columns = (
                        [str(column) for column in raw_columns]
                        if isinstance(raw_columns, list)
                        else []
                    )
                    sheets.append(SheetInfo(name=str(sheet.get("name", "")), columns=columns))
        files.append(
            FileInfo(
                file_id=row["id"],
                name=str(row["original_name"]),
                file_type=file_type,
                page_count=page_count,
                sheets=sheets,
                status=str(row["status"]),
            )
        )
    return files


def search_documents(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
    embedder: Embedder,
    query: str,
    *,
    file_filter: str | None = None,
    limit: int = 5,
) -> list[RetrievedChunk]:
    return HybridRetriever(conn, embedder).search(
        workspace_id,
        query,
        file_filter=file_filter,
        limit=limit,
    )


def read_pages(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
    file: str,
    page_start: int,
    page_end: int,
) -> list[PageText]:
    if page_start < 1 or page_end < page_start:
        raise ToolError("Khoảng trang không hợp lệ")
    workspace_uuid = _as_uuid(workspace_id)
    record = _resolve_file(conn, workspace_uuid, file)
    rows = conn.execute(
        """
        SELECT id, page_number, content, needs_ocr, chunk_index
        FROM chunks
        WHERE workspace_id = %s AND file_id = %s
          AND page_number BETWEEN %s AND %s
        ORDER BY page_number, chunk_index
        """,
        (workspace_uuid, record.id, page_start, page_end),
    ).fetchall()
    pages: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        page_number = int(row["page_number"])
        pages.setdefault(page_number, []).append(row)
    result: list[PageText] = []
    ordered_pages = sorted(pages.items())
    full_texts = [
        "\n\n".join(str(row["content"]) for row in page_rows if str(row["content"]).strip())
        for _, page_rows in ordered_pages
    ]
    limited_texts, _ = _limit_page_texts(full_texts)
    for (page_number, page_rows), text in zip(ordered_pages, limited_texts, strict=False):
        result.append(
            PageText(
                file_id=record.id,
                file_name=record.original_name,
                page_number=page_number,
                text=text,
                needs_ocr=any(bool(row["needs_ocr"]) for row in page_rows),
                passage_ids=[UUID(str(row["id"])) for row in page_rows],
            )
        )
    return result


def _limit_page_texts(texts: list[str]) -> tuple[list[str], bool]:
    if sum(len(text) for text in texts) <= MAX_READ_PAGES_CHARS:
        return texts, False
    budget = MAX_READ_PAGES_CHARS - len(READ_PAGES_TRUNCATION_NOTE)
    limited: list[str] = []
    for text in texts:
        if budget <= 0:
            if limited:
                limited[-1] = f"{limited[-1]}{READ_PAGES_TRUNCATION_NOTE}"
            return limited, True
        if len(text) > budget:
            limited.append(f"{text[:budget]}{READ_PAGES_TRUNCATION_NOTE}")
            return limited, True
        limited.append(text)
        budget -= len(text)
    if limited:
        limited[-1] = f"{limited[-1]}{READ_PAGES_TRUNCATION_NOTE}"
    return limited, True


def describe_table(
    conn: psycopg.Connection[Any],
    workspace_id: UUID | str,
    file: str,
    sheet: str,
) -> TableDescription:
    workspace_uuid = _as_uuid(workspace_id)
    record = _resolve_file(conn, workspace_uuid, file)
    profile = _parse_profile(record.profile)
    if profile is None:
        raise ToolError("Tệp không có thông tin bảng tính")
    raw_sheets = profile.get("sheets", [])
    if not isinstance(raw_sheets, list):
        raise ToolError("Thông tin bảng tính không hợp lệ")
    matched: dict[str, Any] | None = None
    for candidate in raw_sheets:
        if (
            isinstance(candidate, dict)
            and str(candidate.get("name", "")).casefold() == sheet.casefold()
        ):
            matched = candidate
            break
    if matched is None:
        raise ToolError(f"Không tìm thấy trang tính: {sheet}")
    raw_columns = matched.get("columns", [])
    raw_types = matched.get("dtypes", {})
    raw_samples = matched.get("sample_rows", [])
    raw_problems = matched.get("detected_problems", [])
    columns = [str(column) for column in raw_columns] if isinstance(raw_columns, list) else []
    types = (
        {str(key): str(value) for key, value in raw_types.items()}
        if isinstance(raw_types, dict)
        else {}
    )
    sample_rows = (
        [dict(row) for row in raw_samples[:MAX_DATAFRAME_ROWS] if isinstance(row, dict)]
        if isinstance(raw_samples, list)
        else []
    )
    detected_problems = (
        [str(problem) for problem in raw_problems] if isinstance(raw_problems, list) else []
    )
    return TableDescription(
        file_id=record.id,
        file_name=record.original_name,
        sheet=str(matched.get("name", sheet)),
        columns=columns,
        types=types,
        row_count=int(matched.get("row_count", 0)),
        sample_rows=sample_rows,
        detected_problems=detected_problems,
    )
