from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

import pandas as pd
import psycopg
import pymupdf

from core.ingestion.chunking import ChunkInput, chunk_document
from core.ingestion.ocr import OcrEngine
from core.ingestion.parsing import ParsedDocument, ParsedPage, parse_document
from core.ingestion.profiling import profile_spreadsheet, profile_summary_chunks
from core.llm import Embedder
from core.models import ChunkInsert, FileRecord
from core.queue import IngestionJob
from core.repository import (
    get_file,
    replace_chunks,
    set_file_profile,
    set_file_status,
)
from core.storage import FileStorage

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestionOutcome:
    file_id: UUID
    status: Literal["ready", "failed"]
    chunk_count: int = 0
    error: str | None = None


def _log(event: str, run_id: str, **fields: Any) -> None:
    payload = {"event": event, "run_id": run_id, **fields}
    logger.info(json.dumps(payload, ensure_ascii=False))


def _embed_chunks(chunks: list[ChunkInput], embedder: Embedder) -> list[ChunkInsert]:
    non_empty_indices = [index for index, chunk in enumerate(chunks) if chunk.content]
    vectors: list[list[float]] = []
    if non_empty_indices:
        response = embedder.embed([chunks[index].content for index in non_empty_indices])
        if len(response.vectors) != len(non_empty_indices):
            raise ValueError("Embedder returned an unexpected number of vectors")
        vectors = response.vectors

    vector_iterator = iter(vectors)
    inserts: list[ChunkInsert] = []
    for chunk in chunks:
        embedding = next(vector_iterator) if chunk.content else None
        inserts.append(
            ChunkInsert(
                page_number=chunk.page_number,
                section=chunk.section,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                embedding=embedding,
                needs_ocr=chunk.needs_ocr,
            )
        )
    return inserts


def _apply_ocr(
    path: Any,
    document: ParsedDocument,
    ocr_engine: OcrEngine,
) -> ParsedDocument:
    if not any(page.needs_ocr for page in document.pages):
        return document
    pages: list[ParsedPage] = []
    with pymupdf.open(path) as pdf:
        for page in document.pages:
            if not page.needs_ocr:
                pages.append(page)
                continue
            try:
                pdf_page = pdf[page.page_number - 1]
                pixmap = pdf_page.get_pixmap(dpi=200, colorspace=pymupdf.csRGB, alpha=False)
                text = ocr_engine.extract_text(pixmap.tobytes("png")).strip()
            except Exception:
                text = ""
            if text:
                pages.append(ParsedPage(page_number=page.page_number, text=text, needs_ocr=False))
            else:
                pages.append(page)
    return ParsedDocument(pages=pages)


def _write_table_csv(
    *,
    original_storage_path: Path,
    storage: FileStorage,
    sheet_name: str,
    dataframe: pd.DataFrame,
) -> str:
    from core.ingestion.table_paths import table_sheet_component

    safe_sheet = table_sheet_component(sheet_name)
    relative = (
        original_storage_path.parent / "tables" / f"{original_storage_path.stem}_{safe_sheet}.csv"
    ).as_posix()
    target = storage.resolve(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    dataframe.to_csv(target, index=False, date_format="%Y-%m-%d %H:%M:%S")
    return relative


def _write_clean_csv(
    *,
    original_storage_path: Path,
    storage: FileStorage,
    sheet_name: str,
    dataframe: pd.DataFrame,
) -> str:
    safe_sheet = sheet_name.replace("/", "_").replace("\\", "_").strip() or "sheet"
    clean_relative = (
        original_storage_path.parent / f"{original_storage_path.stem}_{safe_sheet}.csv"
    ).as_posix()
    target = storage.resolve(clean_relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    dataframe.to_csv(target, index=False, date_format="%Y-%m-%d %H:%M:%S")
    return clean_relative


def apply_spreadsheet_cleaning(
    conn: psycopg.Connection[Any],
    *,
    file_record: FileRecord,
    storage: FileStorage,
) -> dict[str, Any]:
    if file_record.file_type not in {"xlsx", "csv"}:
        raise ValueError("Tệp không phải bảng tính")
    if file_record.status != "ready":
        raise ValueError("Tệp chưa sẵn sàng để làm sạch")
    path = storage.resolve(file_record.storage_path)
    original_storage_path = Path(file_record.storage_path)

    def write_table_csv(sheet_name: str, dataframe: pd.DataFrame) -> str:
        return _write_table_csv(
            original_storage_path=original_storage_path,
            storage=storage,
            sheet_name=sheet_name,
            dataframe=dataframe,
        )

    def write_clean_csv(sheet_name: str, dataframe: pd.DataFrame) -> str:
        return _write_clean_csv(
            original_storage_path=original_storage_path,
            storage=storage,
            sheet_name=sheet_name,
            dataframe=dataframe,
        )

    profile = profile_spreadsheet(
        path,
        file_record.file_type,
        raw_writer=write_table_csv,
        clean_writer=write_clean_csv,
    )
    profile_payload = profile.model_dump()
    set_file_profile(
        conn,
        workspace_id=file_record.workspace_id,
        file_id=file_record.id,
        profile=profile_payload,
    )
    return profile_payload


def process_ingestion_job(
    conn: psycopg.Connection[Any],
    *,
    job: IngestionJob,
    storage: FileStorage,
    embedder: Embedder,
    ocr_engine: OcrEngine | None = None,
) -> IngestionOutcome:
    run_id = uuid4().hex
    started_at = time.monotonic()
    _log(
        "ingestion_started",
        run_id,
        file_id=str(job.file_id),
        workspace_id=str(job.workspace_id),
    )

    file_record = get_file(conn, workspace_id=job.workspace_id, file_id=job.file_id)
    if file_record is None:
        error = "Không tìm thấy tệp trong không gian làm việc"
        logger.error(
            json.dumps(
                {
                    "event": "ingestion_failed",
                    "run_id": run_id,
                    "file_id": str(job.file_id),
                    "workspace_id": str(job.workspace_id),
                    "error": error,
                },
                ensure_ascii=False,
            )
        )
        return IngestionOutcome(file_id=job.file_id, status="failed", error=error)

    try:
        set_file_status(
            conn,
            workspace_id=job.workspace_id,
            file_id=job.file_id,
            status="processing",
            error_message=None,
        )
        conn.commit()

        path = storage.resolve(file_record.storage_path)
        profile_payload: dict[str, Any] | None = None
        if file_record.file_type in {"xlsx", "csv"}:

            def write_table_csv(sheet_name: str, dataframe: pd.DataFrame) -> str:
                return _write_table_csv(
                    original_storage_path=Path(file_record.storage_path),
                    storage=storage,
                    sheet_name=sheet_name,
                    dataframe=dataframe,
                )

            profile = profile_spreadsheet(
                path,
                file_record.file_type,
                raw_writer=write_table_csv,
            )
            chunk_inputs = profile_summary_chunks(profile)
            profile_payload = profile.model_dump()
        elif file_record.file_type in {"pdf", "docx"}:
            parsed = parse_document(path, file_record.file_type)
            if ocr_engine is not None:
                parsed = _apply_ocr(path, parsed, ocr_engine)
            chunk_inputs = chunk_document(parsed)
        else:
            raise ValueError(f"Định dạng tệp không được hỗ trợ: {file_record.file_type}")

        chunk_inserts = _embed_chunks(chunk_inputs, embedder)

        with conn.transaction():
            replace_chunks(
                conn,
                workspace_id=job.workspace_id,
                file_id=job.file_id,
                chunks=chunk_inserts,
            )
            if profile_payload is not None:
                set_file_profile(
                    conn,
                    workspace_id=job.workspace_id,
                    file_id=job.file_id,
                    profile=profile_payload,
                )
            set_file_status(
                conn,
                workspace_id=job.workspace_id,
                file_id=job.file_id,
                status="ready",
                error_message=None,
            )

        elapsed = round(time.monotonic() - started_at, 3)
        _log(
            "ingestion_completed",
            run_id,
            file_id=str(job.file_id),
            workspace_id=str(job.workspace_id),
            chunk_count=len(chunk_inserts),
            duration_seconds=elapsed,
        )
        return IngestionOutcome(
            file_id=job.file_id,
            status="ready",
            chunk_count=len(chunk_inserts),
        )
    except Exception as exc:
        conn.rollback()
        error = f"Không thể xử lý tệp: {exc}"[:500]
        try:
            set_file_status(
                conn,
                workspace_id=job.workspace_id,
                file_id=job.file_id,
                status="failed",
                error_message=error,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception(
                json.dumps(
                    {
                        "event": "ingestion_failed_to_mark_failed",
                        "run_id": run_id,
                        "file_id": str(job.file_id),
                        "workspace_id": str(job.workspace_id),
                    }
                )
            )
        elapsed = round(time.monotonic() - started_at, 3)
        logger.error(
            json.dumps(
                {
                    "event": "ingestion_failed",
                    "run_id": run_id,
                    "file_id": str(job.file_id),
                    "workspace_id": str(job.workspace_id),
                    "error": error,
                    "duration_seconds": elapsed,
                },
                ensure_ascii=False,
            )
        )
        return IngestionOutcome(file_id=job.file_id, status="failed", error=error)
