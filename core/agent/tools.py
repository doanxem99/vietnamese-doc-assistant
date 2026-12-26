from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict

from core.ingestion.table_paths import table_mount_name
from core.llm import Embedder, ToolDefinition
from core.retrieval.hybrid import RetrievedChunk
from core.retrieval.tools import ToolError
from core.retrieval.tools import describe_table as retrieve_describe_table
from core.retrieval.tools import list_files as retrieve_list_files
from core.retrieval.tools import read_pages as retrieve_read_pages
from core.retrieval.tools import search_documents as retrieve_search_documents
from core.sandbox.runner import SandboxRunner

TOOL_DEFINITIONS: list[ToolDefinition] = [
    ToolDefinition(
        name="list_files",
        description="List workspace files, types, page counts, and spreadsheet sheets/columns.",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    ToolDefinition(
        name="search_documents",
        description="Search document passages with hybrid retrieval.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "file_filter": {
                    "type": "string",
                    "description": (
                        "Optional file name fragment; one customer's contract is one file."
                    ),
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    ),
    ToolDefinition(
        name="read_pages",
        description=(
            "Read full text of pages from a document. Returns passage_ids that can be cited."
        ),
        parameters={
            "type": "object",
            "properties": {
                "file": {"type": "string"},
                "page_start": {"type": "integer", "minimum": 1},
                "page_end": {"type": "integer", "minimum": 1},
            },
            "required": ["file", "page_start", "page_end"],
            "additionalProperties": False,
        },
    ),
    ToolDefinition(
        name="describe_table",
        description=(
            "Describe a spreadsheet sheet: columns, types, row count, sample rows, problems."
        ),
        parameters={
            "type": "object",
            "properties": {
                "file": {"type": "string"},
                "sheet": {"type": "string"},
            },
            "required": ["file", "sheet"],
            "additionalProperties": False,
        },
    ),
    ToolDefinition(
        name="run_python",
        description=(
            "Execute Python code in an isolated sandbox with /data read-only and /output writable. "
            "Use pandas, numpy, matplotlib; save charts to /output."
        ),
        parameters={
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
            "additionalProperties": False,
        },
    ),
    ToolDefinition(
        name="final_answer",
        description="Finish the run with answer text, citation chunk ids, and run_python run ids.",
        parameters={
            "type": "object",
            "properties": {
                "answer": {"type": "string"},
                "citations": {"type": "array", "items": {"type": "string"}},
                "artifacts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["answer", "citations", "artifacts"],
            "additionalProperties": False,
        },
    ),
]


class ToolOutput(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    content: str
    data: Any = None
    is_error: bool = False


class AgentToolkit(Protocol):
    def execute(self, tool_name: str, arguments: dict[str, Any]) -> ToolOutput: ...


def _parse_profile_value(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        try:
            parsed: Any = json.loads(value)
        except json.JSONDecodeError:
            return None
    else:
        parsed = value
    return parsed if isinstance(parsed, dict) else None


class WorkspaceToolkit:
    def __init__(
        self,
        *,
        conn: psycopg.Connection[Any],
        workspace_id: UUID,
        embedder: Embedder,
        sandbox_runner: SandboxRunner,
    ) -> None:
        self._conn = conn
        self._workspace_id = workspace_id
        self._embedder = embedder
        self._sandbox_runner = sandbox_runner

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> ToolOutput:
        try:
            if tool_name == "list_files":
                files = retrieve_list_files(self._conn, self._workspace_id)
                content = json.dumps(
                    [file.model_dump(mode="json") for file in files],
                    ensure_ascii=False,
                )
                return ToolOutput(content=content, data=files)

            if tool_name == "search_documents":
                query = arguments.get("query")
                if not isinstance(query, str) or not query.strip():
                    raise ValueError("query must be a non-empty string")
                file_filter = arguments.get("file_filter")
                if file_filter is not None and not isinstance(file_filter, str):
                    raise ValueError("file_filter must be a string")
                results = retrieve_search_documents(
                    self._conn,
                    self._workspace_id,
                    self._embedder,
                    query,
                    file_filter=file_filter,
                    limit=5,
                )
                content = json.dumps(
                    [result.model_dump(mode="json") for result in results],
                    ensure_ascii=False,
                )
                return ToolOutput(content=content, data=results)

            if tool_name == "read_pages":
                file = arguments.get("file")
                page_start = arguments.get("page_start")
                page_end = arguments.get("page_end")
                if (
                    not isinstance(file, str)
                    or not isinstance(page_start, int)
                    or not isinstance(page_end, int)
                ):
                    raise ValueError("file, page_start, and page_end are required")
                pages = retrieve_read_pages(
                    self._conn,
                    self._workspace_id,
                    file,
                    page_start,
                    page_end,
                )
                content = json.dumps(
                    [page.model_dump(mode="json") for page in pages],
                    ensure_ascii=False,
                )
                return ToolOutput(content=content, data=pages)

            if tool_name == "describe_table":
                file = arguments.get("file")
                sheet = arguments.get("sheet")
                if not isinstance(file, str) or not isinstance(sheet, str):
                    raise ValueError("file and sheet are required")
                description = retrieve_describe_table(
                    self._conn,
                    self._workspace_id,
                    file,
                    sheet,
                )
                return ToolOutput(
                    content=json.dumps(description.model_dump(mode="json"), ensure_ascii=False),
                    data=description,
                )

            if tool_name == "run_python":
                code = arguments.get("code")
                if not isinstance(code, str) or not code.strip():
                    raise ValueError("code must be a non-empty string")
                rows = self._conn.execute(
                    "SELECT original_name, storage_path, profile FROM files "
                    "WHERE workspace_id = %s AND status = 'ready' "
                    "AND file_type IN ('xlsx', 'csv') "
                    "ORDER BY created_at, id",
                    (self._workspace_id,),
                ).fetchall()
                data_files: dict[str, str] = {}
                for row in rows:
                    original_name = str(row["original_name"])
                    storage_path = str(row["storage_path"])
                    data_files[original_name] = storage_path
                    profile = _parse_profile_value(row["profile"])
                    if profile is None:
                        continue
                    raw_sheets = profile.get("sheets", [])
                    if not isinstance(raw_sheets, list):
                        continue
                    for raw_sheet in raw_sheets:
                        if not isinstance(raw_sheet, dict):
                            continue
                        sheet_name = str(raw_sheet.get("name", ""))
                        clean_path = raw_sheet.get("clean_csv_path")
                        table_path = raw_sheet.get("table_csv_path")
                        if isinstance(clean_path, str) and clean_path:
                            clean_name = f"clean/{Path(original_name).stem}_{sheet_name}.csv"
                            data_files[clean_name] = clean_path
                        if isinstance(table_path, str) and table_path:
                            source = (
                                clean_path
                                if isinstance(clean_path, str) and clean_path
                                else table_path
                            )
                            data_files[table_mount_name(original_name, sheet_name)] = str(source)
                result = self._sandbox_runner.run_python(
                    self._workspace_id,
                    code,
                    data_files=data_files,
                )
                return ToolOutput(
                    content=json.dumps(result.model_dump(mode="json"), ensure_ascii=False),
                    data=result,
                )

            return ToolOutput(content=f"Lỗi công cụ: không hỗ trợ {tool_name}", is_error=True)
        except (ToolError, ValueError, KeyError, TypeError) as exc:
            return ToolOutput(
                content=f"Lỗi công cụ {tool_name}: {exc}",
                is_error=True,
            )


def is_search_result_list(data: Any) -> bool:
    return isinstance(data, list) and all(isinstance(item, RetrievedChunk) for item in data)
