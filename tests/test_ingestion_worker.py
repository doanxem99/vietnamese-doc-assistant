from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
import psycopg
import pytest
import redis

from apps.api.config import Settings
from apps.worker.main import Worker
from core.ingestion.pipeline import process_ingestion_job
from core.llm import EmbeddingResponse, TokenUsage
from core.models import FileRecord
from core.queue import IngestionJob, RedisJobQueue
from core.repository import create_file, create_workspace, get_file
from core.storage import FileStorage
from evals.data.generate_documents import generate_documents
from evals.data.generate_spreadsheets import generate_expense_rows, generate_spreadsheets

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


class FakeEmbedder:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        if self.fail:
            raise RuntimeError("embedding service failed")
        self.calls.append(list(texts))
        return EmbeddingResponse(
            vectors=[[0.1, 0.2, 0.3] for _ in texts],
            usage=TokenUsage(prompt_tokens=len(texts), total_tokens=len(texts)),
        )


@pytest.fixture(scope="module")
def sample_files(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("ingestion_samples")
    generate_documents(output_dir)
    generate_spreadsheets(output_dir)
    return output_dir


def _queue_file(
    *,
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
    queue: RedisJobQueue,
    source_path: Path,
    file_type: str,
    workspace_id: UUID,
) -> FileRecord:
    storage = FileStorage(upload_dir)
    file_id = uuid4()
    content = source_path.read_bytes()
    storage_path = storage.save(
        workspace_id=workspace_id,
        file_id=file_id,
        extension=source_path.suffix,
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace_id,
        original_name=source_path.name,
        file_type=file_type,
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db_conn.commit()
    queue.enqueue(file_id=record.id, workspace_id=workspace_id)
    return record


def _make_settings(upload_dir: Path) -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=upload_dir,
    )


def _json_log_records(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for record in caplog.records:
        message = record.getMessage()
        if message.startswith("{"):
            records.append(json.loads(message))
    return records


def test_worker_consumes_redis_job_and_ingests_contract_pdf(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
    upload_dir: Path,
    sample_files: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del redis_client
    caplog.set_level(logging.INFO)
    workspace = create_workspace(db_conn, "Ingestion workspace")
    db_conn.commit()
    queue = RedisJobQueue(TEST_REDIS_URL)
    record = _queue_file(
        db_conn=db_conn,
        upload_dir=upload_dir,
        queue=queue,
        source_path=sample_files / "customer_contract_an_nhien.pdf",
        file_type="pdf",
        workspace_id=workspace.id,
    )
    embedder = FakeEmbedder()
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=FileStorage(upload_dir),
        embedder=embedder,
    )

    outcome = worker.process_next_job(timeout=1)

    assert outcome is not None
    assert outcome.status == "ready"
    assert outcome.chunk_count > 0
    stored_file = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert stored_file is not None
    assert stored_file.status == "ready"
    assert stored_file.error_message is None

    chunks = db_conn.execute(
        "SELECT page_number, section, content, needs_ocr, embedding IS NOT NULL AS has_embedding "
        "FROM chunks WHERE file_id = %s ORDER BY chunk_index",
        (record.id,),
    ).fetchall()
    assert len(chunks) == outcome.chunk_count
    assert all(chunk["page_number"] is not None for chunk in chunks)
    assert any(
        chunk["page_number"] == 2 and chunk["section"] and "Điều 2" in chunk["section"]
        for chunk in chunks
    )
    assert all(chunk["needs_ocr"] is False for chunk in chunks)
    assert any(chunk["has_embedding"] for chunk in chunks)
    assert embedder.calls

    logs = _json_log_records(caplog)
    started = next(record for record in logs if record["event"] == "ingestion_started")
    completed = next(record for record in logs if record["event"] == "ingestion_completed")
    assert started["run_id"] == completed["run_id"]
    assert started["file_id"] == str(record.id)
    queue.close()


def test_failed_ingestion_marks_file_failed_and_leaves_no_partial_chunks(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
    upload_dir: Path,
    sample_files: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del redis_client
    caplog.set_level(logging.INFO)
    workspace = create_workspace(db_conn, "Failure workspace")
    db_conn.commit()
    queue = RedisJobQueue(TEST_REDIS_URL)
    record = _queue_file(
        db_conn=db_conn,
        upload_dir=upload_dir,
        queue=queue,
        source_path=sample_files / "customer_contract_an_nhien.pdf",
        file_type="pdf",
        workspace_id=workspace.id,
    )
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=FileStorage(upload_dir),
        embedder=FakeEmbedder(fail=True),
    )

    outcome = worker.process_next_job(timeout=1)

    assert outcome is not None
    assert outcome.status == "failed"
    stored_file = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert stored_file is not None
    assert stored_file.status == "failed"
    assert stored_file.error_message is not None
    assert "Không thể xử lý tệp" in stored_file.error_message
    chunks_count = db_conn.execute(
        "SELECT count(*) AS count FROM chunks WHERE file_id = %s", (record.id,)
    ).fetchone()
    assert chunks_count is not None
    assert chunks_count["count"] == 0

    logs = _json_log_records(caplog)
    started = next(record for record in logs if record["event"] == "ingestion_started")
    failed = next(record for record in logs if record["event"] == "ingestion_failed")
    assert started["run_id"] == failed["run_id"]
    assert failed["file_id"] == str(record.id)
    queue.close()


def test_scanned_invoice_without_ocr_engine_fails_with_vietnamese_message(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
    upload_dir: Path,
    sample_files: Path,
) -> None:
    del redis_client
    workspace = create_workspace(db_conn, "OCR workspace")
    db_conn.commit()
    queue = RedisJobQueue(TEST_REDIS_URL)
    record = _queue_file(
        db_conn=db_conn,
        upload_dir=upload_dir,
        queue=queue,
        source_path=sample_files / "invoice_HD-2026-001.pdf",
        file_type="pdf",
        workspace_id=workspace.id,
    )
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=FileStorage(upload_dir),
        embedder=FakeEmbedder(),
    )

    outcome = worker.process_next_job(timeout=1)

    assert outcome is not None
    assert outcome.status == "failed"
    assert outcome.error == "Không đọc được văn bản trong tệp."
    stored = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert stored is not None
    assert stored.status == "failed"
    assert stored.error_message == "Không đọc được văn bản trong tệp."
    assert stored.retryable is False
    chunks = db_conn.execute(
        "SELECT count(*) AS count FROM chunks WHERE file_id = %s",
        (record.id,),
    ).fetchone()
    assert chunks is not None and chunks["count"] == 0
    queue.close()


def test_spreadsheet_ingestion_stores_profile_and_summary_chunks(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
    upload_dir: Path,
    sample_files: Path,
) -> None:
    del redis_client
    workspace = create_workspace(db_conn, "Spreadsheet workspace")
    db_conn.commit()
    queue = RedisJobQueue(TEST_REDIS_URL)
    record = _queue_file(
        db_conn=db_conn,
        upload_dir=upload_dir,
        queue=queue,
        source_path=sample_files / "sales_2026.xlsx",
        file_type="xlsx",
        workspace_id=workspace.id,
    )
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=FileStorage(upload_dir),
        embedder=FakeEmbedder(),
    )

    outcome = worker.process_next_job(timeout=1)

    assert outcome is not None
    assert outcome.status == "ready"
    row = db_conn.execute(
        "SELECT status, profile FROM files WHERE id = %s", (record.id,)
    ).fetchone()
    assert row is not None
    assert row["status"] == "ready"
    assert row["profile"] is not None
    profile = row["profile"]
    if isinstance(profile, str):
        profile = json.loads(profile)
    assert [sheet["name"] for sheet in profile["sheets"]] == ["Đơn hàng", "Khách hàng"]
    assert profile["sheets"][0]["row_count"] == 3000
    chunks = db_conn.execute(
        "SELECT content, embedding IS NOT NULL AS has_embedding FROM chunks "
        "WHERE file_id = %s ORDER BY chunk_index",
        (record.id,),
    ).fetchall()
    assert len(chunks) == 2
    assert all(chunk["has_embedding"] for chunk in chunks)
    assert "Đơn hàng" in chunks[0]["content"]
    queue.close()


def test_csv_ingestion_reports_problems_without_cleaning(
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
    sample_files: Path,
) -> None:
    workspace = create_workspace(db_conn, "Clean spreadsheet workspace")
    db_conn.commit()
    storage = FileStorage(upload_dir)
    file_id = uuid4()
    content = (sample_files / "expenses_2026.csv").read_bytes()
    storage_path = storage.save(
        workspace_id=workspace.id,
        file_id=file_id,
        extension=".csv",
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace.id,
        original_name="expenses_2026.csv",
        file_type="csv",
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db_conn.commit()

    outcome = process_ingestion_job(
        db_conn,
        job=IngestionJob(file_id=record.id, workspace_id=workspace.id),
        storage=storage,
        embedder=FakeEmbedder(),
    )

    assert outcome.status == "ready"
    stored = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert stored is not None
    assert stored.profile is not None
    sheet = stored.profile["sheets"][0]
    assert (
        "Cột Ngày có 3 định dạng ngày: dd/mm/yyyy, yyyy-mm-dd, dd-mm-yyyy"
        in sheet["detected_problems"]
    )
    assert any(
        "Số tiền" in problem and "dấu chấm" in problem for problem in sheet["detected_problems"]
    )
    assert sheet["clean_csv_path"] is None
    raw_table_path = sheet["table_csv_path"]
    assert isinstance(raw_table_path, str) and raw_table_path.endswith("_CSV.csv")
    raw_table = storage.resolve(raw_table_path)
    assert raw_table.read_text(encoding="utf-8").splitlines()[0].startswith("Ngày,")
    original_path = storage.resolve(storage_path)
    assert original_path.read_bytes() == content
    assert sorted(path.name for path in original_path.parent.iterdir()) == sorted(
        [original_path.name, "tables"]
    )


def test_apply_spreadsheet_cleaning_writes_copy_without_modifying_original(
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
    sample_files: Path,
) -> None:
    from core.ingestion.pipeline import apply_spreadsheet_cleaning

    workspace = create_workspace(db_conn, "Confirmed clean workspace")
    db_conn.commit()
    storage = FileStorage(upload_dir)
    file_id = uuid4()
    content = (sample_files / "expenses_2026.csv").read_bytes()
    storage_path = storage.save(
        workspace_id=workspace.id,
        file_id=file_id,
        extension=".csv",
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace.id,
        original_name="expenses_2026.csv",
        file_type="csv",
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db_conn.commit()
    outcome = process_ingestion_job(
        db_conn,
        job=IngestionJob(file_id=record.id, workspace_id=workspace.id),
        storage=storage,
        embedder=FakeEmbedder(),
    )
    assert outcome.status == "ready"
    assert record.profile is None
    ingested = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert ingested is not None

    applied = apply_spreadsheet_cleaning(db_conn, file_record=ingested, storage=storage)
    db_conn.commit()

    assert applied["sheets"][0]["detected_problems"]
    clean_path = applied["sheets"][0]["clean_csv_path"]
    assert isinstance(clean_path, str)
    original_path = storage.resolve(storage_path)
    assert original_path.read_bytes() == content
    clean_file = storage.resolve(clean_path)
    assert clean_file.is_file()
    assert clean_file.parent == original_path.parent

    clean = pd.read_csv(clean_file)
    expected_total = sum(row[3] for row in generate_expense_rows())
    assert int(clean["Số tiền"].sum()) == expected_total
    assert clean["Ngày"].astype(str).str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()


def test_scanned_invoice_uses_ocr_engine_when_available(
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
    sample_files: Path,
) -> None:
    from core.queue import IngestionJob

    class FakeOcr:
        def extract_text(self, image_bytes: bytes) -> str:
            assert image_bytes
            return "Hóa đơn HD-2026-001 tổng cộng 1.234.567 đồng"

    workspace = create_workspace(db_conn, "OCR engine workspace")
    db_conn.commit()
    storage = FileStorage(upload_dir)
    file_id = uuid4()
    content = (sample_files / "invoice_HD-2026-001.pdf").read_bytes()
    storage_path = storage.save(
        workspace_id=workspace.id,
        file_id=file_id,
        extension=".pdf",
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace.id,
        original_name="invoice_HD-2026-001.pdf",
        file_type="pdf",
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db_conn.commit()

    outcome = process_ingestion_job(
        db_conn,
        job=IngestionJob(file_id=record.id, workspace_id=workspace.id),
        storage=storage,
        embedder=FakeEmbedder(),
        ocr_engine=FakeOcr(),
    )

    assert outcome.status == "ready"
    chunks = db_conn.execute(
        "SELECT content, needs_ocr, embedding IS NOT NULL AS has_embedding "
        "FROM chunks WHERE file_id = %s",
        (record.id,),
    ).fetchall()
    assert len(chunks) == 1
    assert "1234567" in chunks[0]["content"]
    assert chunks[0]["needs_ocr"] is False
    assert chunks[0]["has_embedding"] is True


def test_worker_run_forever_continues_after_queue_error(
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
) -> None:
    db_conn.commit()

    class FlakyQueue:
        def __init__(self) -> None:
            self.calls = 0

        def enqueue(self, file_id: UUID, workspace_id: UUID) -> None:
            del file_id, workspace_id

        def enqueue_if_absent(self, file_id: UUID, workspace_id: UUID) -> None:
            del file_id, workspace_id

        def dequeue(self, timeout: int = 5) -> IngestionJob | None:
            del timeout
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("redis unavailable")
            return None

    queue = FlakyQueue()
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=FileStorage(upload_dir),
        embedder=FakeEmbedder(),
    )

    worker.run_forever(max_iterations=2, sleep_seconds=0)

    assert queue.calls == 2


def test_worker_recovers_processing_file_and_fails_after_two_attempts(
    db_conn: psycopg.Connection[dict[str, Any]],
    redis_client: redis.Redis,
    upload_dir: Path,
    sample_files: Path,
) -> None:
    del redis_client
    workspace = create_workspace(db_conn, "Recovery workspace")
    db_conn.commit()
    storage = FileStorage(upload_dir)
    file_id = uuid4()
    content = (sample_files / "customer_contract_an_nhien.pdf").read_bytes()
    storage_path = storage.save(
        workspace_id=workspace.id,
        file_id=file_id,
        extension=".pdf",
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace.id,
        original_name="customer_contract_an_nhien.pdf",
        file_type="pdf",
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db_conn.execute(
        "UPDATE files SET status = 'processing', ingestion_attempts = 1 WHERE id = %s",
        (record.id,),
    )
    db_conn.commit()
    queue = RedisJobQueue(TEST_REDIS_URL)
    worker = Worker(
        settings=_make_settings(upload_dir),
        queue=queue,
        storage=storage,
        embedder=FakeEmbedder(),
    )

    worker.recover_unfinished()
    recovered = get_file(db_conn, workspace_id=workspace.id, file_id=record.id)
    assert recovered is not None
    assert recovered.status == "queued"
    assert queue.contains(record.id)
    outcome = worker.process_next_job(timeout=1)
    assert outcome is not None and outcome.status == "ready"

    failed_id = uuid4()
    failed_path = storage.save(
        workspace_id=workspace.id,
        file_id=failed_id,
        extension=".pdf",
        content=content,
    )
    failed_record = create_file(
        db_conn,
        file_id=failed_id,
        workspace_id=workspace.id,
        original_name="second.pdf",
        file_type="pdf",
        size_bytes=len(content),
        storage_path=failed_path,
    )
    db_conn.execute(
        "UPDATE files SET status = 'processing', ingestion_attempts = 2 WHERE id = %s",
        (failed_record.id,),
    )
    db_conn.commit()

    worker.recover_unfinished()
    marked = get_file(db_conn, workspace_id=workspace.id, file_id=failed_record.id)
    assert marked is not None
    assert marked.status == "failed"
    assert marked.error_message is not None and "2 lần" in marked.error_message
    queue.close()


def test_process_ingestion_job_missing_file_returns_failed(
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
) -> None:
    from core.queue import IngestionJob

    outcome = process_ingestion_job(
        db_conn,
        job=IngestionJob(file_id=uuid4(), workspace_id=uuid4()),
        storage=FileStorage(upload_dir),
        embedder=FakeEmbedder(),
    )

    assert outcome.status == "failed"
    assert outcome.error is not None
