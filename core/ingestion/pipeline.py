from __future__ import annotations

import json
import logging
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

import pandas as pd
import psycopg
import pymupdf

from core.ingestion.chunking import ChunkInput, chunk_document
from core.ingestion.normalization import build_search_text, normalize_text_nfc
from core.ingestion.ocr import OcrEngine
from core.ingestion.parsing import ParsedDocument, ParsedPage, parse_document
from core.ingestion.profiling import profile_spreadsheet, profile_summary_chunks
from core.llm import Embedder
from core.models import ChunkInsert, FileRecord
from core.queue import IngestionJob
from core.repository import (
    get_file,
    increment_ingestion_attempts,
    replace_chunks,
    set_file_profile,
    set_file_status,
)
from core.storage import FileStorage

logger = logging.getLogger(__name__)

EMBED_BATCH_SIZE = 100
MAX_OCR_IMAGE_SIDE = 3500
MAX_UNPACKED_BYTES = 200 * 1024 * 1024


class IngestionError(Exception):
    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.user_message = message
        self.retryable = retryable


def _failure_details(exc: Exception) -> tuple[str, bool]:
    if isinstance(exc, IngestionError):
        return exc.user_message, exc.retryable
    if isinstance(exc, MemoryError):
        return "Tệp quá lớn để xử lý.", False
    if isinstance(exc, UnicodeDecodeError):
        return "Không đọc được mã hóa văn bản của tệp.", False
    if isinstance(exc, zipfile.BadZipFile):
        return "Tệp bị hỏng hoặc không đúng định dạng.", False
    if isinstance(exc, TimeoutError):
        return "Xử lý tệp mất quá nhiều thời gian.", True
    return "Không thể xử lý tệp. Vui lòng thử lại sau.", True


def _check_unpacked_size(path: Path) -> None:
    if path.suffix.lower() not in {".xlsx", ".docx"}:
        return
    try:
        with zipfile.ZipFile(path) as archive:
            total = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise IngestionError("Tệp bị hỏng hoặc không đúng định dạng.", retryable=False) from exc
    if total > MAX_UNPACKED_BYTES:
        raise IngestionError("Tệp nén quá lớn để xử lý.", retryable=False)


@dataclass(frozen=True)
class IngestionOutcome:
    file_id: UUID
    status: Literal["ready", "failed"]
    chunk_count: int = 0
    error: str | None = None


def _log(event: str, run_id: str, **fields: Any) -> None:
    payload = {"event": event, "run_id": run_id, **fields}
    logger.info(json.dumps(payload, ensure_ascii=False))


def _embedding_input(
    file_name: str,
    chunk: ChunkInput,
) -> str:
    return " ".join(
        part
        for part in (
            normalize_text_nfc(file_name),
            normalize_text_nfc(chunk.section or ""),
            normalize_text_nfc(chunk.content),
        )
        if part
    )


def _embed_chunks(
    chunks: list[ChunkInput],
    embedder: Embedder,
    *,
    file_name: str = "",
) -> list[ChunkInsert]:
    inserts: list[ChunkInsert] = []
    non_empty = [chunk for chunk in chunks if chunk.content]
    vectors: list[list[float]] = []
    for start in range(0, len(non_empty), EMBED_BATCH_SIZE):
        batch = non_empty[start : start + EMBED_BATCH_SIZE]
        response = embedder.embed([_embedding_input(file_name, chunk) for chunk in batch])
        if len(response.vectors) != len(batch):
            raise IngestionError("Không thể xử lý tệp: không tạo được chỉ mục tìm kiếm.")
        vectors.extend(response.vectors)
    vector_iterator = iter(vectors)
    for chunk in chunks:
        embedding = next(vector_iterator) if chunk.content else None
        content = normalize_text_nfc(chunk.content)
        inserts.append(
            ChunkInsert(
                page_number=chunk.page_number,
                section=chunk.section,
                chunk_index=chunk.chunk_index,
                content=content,
                embedding=embedding,
                needs_ocr=chunk.needs_ocr,
                search_text=build_search_text(file_name, chunk.section, content),
            )
        )
    return inserts


def _apply_ocr(
    path: Path,
    document: ParsedDocument,
    ocr_engine: OcrEngine,
) -> tuple[ParsedDocument, int]:
    if not any(page.needs_ocr for page in document.pages):
        return document, 0
    pages: list[ParsedPage] = []
    unreadable = 0
    with pymupdf.open(path) as pdf:
        for page in document.pages:
            if not page.needs_ocr:
                pages.append(page)
                continue
            try:
                pdf_page = pdf[page.page_number - 1]
                max_side = max(pdf_page.rect.width, pdf_page.rect.height)
                dpi = 200
                if max_side > 0:
                    dpi = min(200, max(72, int(MAX_OCR_IMAGE_SIDE * 72 / max_side)))
                pixmap = pdf_page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
                text = ocr_engine.extract_text(pixmap.tobytes("png")).strip()
            except Exception:
                logger.exception("OCR failed for page %s", page.page_number)
                text = ""
            if text:
                combined = "\n".join(part for part in (page.text.strip(), text) if part)
                pages.append(
                    ParsedPage(page_number=page.page_number, text=combined, needs_ocr=False)
                )
            else:
                unreadable += 1
                pages.append(page)
    return ParsedDocument(pages=pages), unreadable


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
        increment_ingestion_attempts(
            conn,
            workspace_id=job.workspace_id,
            file_id=job.file_id,
        )
        set_file_status(
            conn,
            workspace_id=job.workspace_id,
            file_id=job.file_id,
            status="processing",
            error_message=None,
            retryable=True,
        )
        conn.commit()

        path = storage.resolve(file_record.storage_path)
        _check_unpacked_size(path)
        profile_payload: dict[str, Any] | None = None
        ocr_warning: str | None = None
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
            if ocr_engine is not None and any(page.needs_ocr for page in parsed.pages):
                parsed, _unreadable = _apply_ocr(path, parsed, ocr_engine)
            if not any(page.text.strip() for page in parsed.pages):
                raise IngestionError(
                    "Không đọc được văn bản trong tệp.",
                    retryable=False,
                )
            unreadable_pages = sum(1 for page in parsed.pages if page.needs_ocr)
            if unreadable_pages:
                ocr_warning = f"{unreadable_pages} trang không đọc được văn bản."
            if parsed.problems:
                doc_warning = " ".join(parsed.problems)
                ocr_warning = f"{ocr_warning} {doc_warning}".strip() if ocr_warning else doc_warning
            chunk_inputs = chunk_document(parsed)
        else:
            raise IngestionError(
                f"Định dạng tệp không được hỗ trợ: {file_record.file_type}",
                retryable=False,
            )

        chunk_inserts = _embed_chunks(
            chunk_inputs,
            embedder,
            file_name=file_record.original_name,
        )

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
                error_message=ocr_warning,
                retryable=True,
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
            error=ocr_warning,
        )
    except Exception as exc:
        conn.rollback()
        error, retryable = _failure_details(exc)
        try:
            set_file_status(
                conn,
                workspace_id=job.workspace_id,
                file_id=job.file_id,
                status="failed",
                error_message=error,
                retryable=retryable,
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
        logger.exception(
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
