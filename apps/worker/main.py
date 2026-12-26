from __future__ import annotations

import json
import logging
import multiprocessing
import os
import time
from typing import Any

import psycopg
from psycopg.rows import dict_row

from apps.api.config import Settings
from core.db import run_migrations
from core.ingestion.ocr import create_default_ocr_engine
from core.ingestion.pipeline import IngestionOutcome, process_ingestion_job
from core.llm import Embedder, OpenCodeGoClient, OpenCodeGoConfig
from core.queue import IngestionJob, JobQueue, RedisJobQueue
from core.repository import (
    list_unfinished_ingestion_files,
    set_file_status,
)
from core.storage import FileStorage

logger = logging.getLogger(__name__)

DEFAULT_JOB_TIMEOUT_SECONDS = 600.0
MAX_INGESTION_ATTEMPTS = 2
PERMANENT_TIMEOUT_MESSAGE = "Xử lý tệp vượt quá giới hạn 10 phút."


def _child_ingest_job(settings: Settings, job: IngestionJob, connection: Any) -> None:
    try:
        storage = FileStorage(settings.upload_dir)
        embedder = OpenCodeGoClient(OpenCodeGoConfig.from_env())
        ocr_engine = create_default_ocr_engine()
        with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
            outcome = process_ingestion_job(
                conn,
                job=job,
                storage=storage,
                embedder=embedder,
                ocr_engine=ocr_engine,
            )
        connection.send(("ok", outcome))
    except Exception as exc:
        connection.send(("error", str(exc)))
    finally:
        connection.close()


class Worker:
    def __init__(
        self,
        *,
        settings: Settings,
        queue: JobQueue | None = None,
        storage: FileStorage | None = None,
        embedder: Embedder | None = None,
        isolate_jobs: bool = False,
        job_timeout_seconds: float = DEFAULT_JOB_TIMEOUT_SECONDS,
        child_target: Any = None,
    ) -> None:
        self._settings = settings
        self._queue: JobQueue = queue or RedisJobQueue(settings.redis_url)
        self._storage = storage or FileStorage(settings.upload_dir)
        self._embedder: Embedder = embedder or OpenCodeGoClient(OpenCodeGoConfig.from_env())
        self._ocr_engine = create_default_ocr_engine()
        self._isolate_jobs = isolate_jobs
        self._job_timeout_seconds = job_timeout_seconds
        self._child_target = child_target or _child_ingest_job

    def process_next_job(self, timeout: int = 1) -> IngestionOutcome | None:
        job = self._queue.dequeue(timeout=timeout)
        if job is None:
            return None
        if self._isolate_jobs:
            return self._process_isolated_job(job)
        with psycopg.connect(self._settings.database_url, row_factory=dict_row) as conn:
            return process_ingestion_job(
                conn,
                job=job,
                storage=self._storage,
                embedder=self._embedder,
                ocr_engine=self._ocr_engine,
            )

    def _process_isolated_job(self, job: IngestionJob) -> IngestionOutcome:
        context: Any = multiprocessing.get_context("fork" if hasattr(os, "fork") else "spawn")
        receive_conn, send_conn = context.Pipe(duplex=False)
        process = context.Process(
            target=self._child_target,
            args=(self._settings, job, send_conn),
            daemon=True,
        )
        process.start()
        send_conn.close()
        try:
            if not receive_conn.poll(self._job_timeout_seconds):
                process.terminate()
                process.join(timeout=5)
                if process.is_alive():
                    process.kill()
                with psycopg.connect(self._settings.database_url, row_factory=dict_row) as conn:
                    set_file_status(
                        conn,
                        workspace_id=job.workspace_id,
                        file_id=job.file_id,
                        status="failed",
                        error_message=PERMANENT_TIMEOUT_MESSAGE,
                        retryable=True,
                    )
                    conn.commit()
                return IngestionOutcome(
                    file_id=job.file_id,
                    status="failed",
                    error=PERMANENT_TIMEOUT_MESSAGE,
                )
            try:
                status, payload = receive_conn.recv()
            except (EOFError, OSError):
                error = "Không thể xử lý tệp. Vui lòng thử lại sau."
                with psycopg.connect(self._settings.database_url, row_factory=dict_row) as conn:
                    set_file_status(
                        conn,
                        workspace_id=job.workspace_id,
                        file_id=job.file_id,
                        status="failed",
                        error_message=error,
                        retryable=True,
                    )
                    conn.commit()
                return IngestionOutcome(file_id=job.file_id, status="failed", error=error)
        finally:
            receive_conn.close()
            process.join(timeout=5)
        if status == "ok" and isinstance(payload, IngestionOutcome):
            return payload
        error = str(payload) if payload else "Không thể xử lý tệp."
        logger.error(
            json.dumps(
                {
                    "event": "worker_child_error",
                    "file_id": str(job.file_id),
                    "workspace_id": str(job.workspace_id),
                    "error": error,
                },
                ensure_ascii=False,
            )
        )
        return IngestionOutcome(file_id=job.file_id, status="failed", error=error)

    def recover_unfinished(self) -> None:
        with psycopg.connect(self._settings.database_url, row_factory=dict_row) as conn:
            rows = list_unfinished_ingestion_files(conn)
            for row in rows:
                file_id = row["id"]
                workspace_id = row["workspace_id"]
                attempts = int(row["ingestion_attempts"] or 0)
                if attempts >= MAX_INGESTION_ATTEMPTS:
                    set_file_status(
                        conn,
                        workspace_id=workspace_id,
                        file_id=file_id,
                        status="failed",
                        error_message=(
                            "Không thể hoàn tất xử lý tệp sau 2 lần thử. Vui lòng thử lại."
                        ),
                        retryable=True,
                    )
                    continue
                conn.execute(
                    "UPDATE files SET status = 'queued', updated_at = now() "
                    "WHERE id = %s AND workspace_id = %s",
                    (file_id, workspace_id),
                )
                # shortcut: single worker only, so requeue without a distributed lock is safe.
                self._queue.enqueue_if_absent(file_id, workspace_id)
            conn.commit()

    def run_forever(
        self,
        *,
        max_iterations: int | None = None,
        sleep_seconds: float = 5.0,
    ) -> None:
        self.recover_unfinished()
        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            iterations += 1
            try:
                self.process_next_job(timeout=5)
            except Exception as exc:
                logger.exception(
                    json.dumps(
                        {"event": "worker_error", "error": str(exc)},
                        ensure_ascii=False,
                    )
                )
                time.sleep(sleep_seconds)
                try:
                    self.recover_unfinished()
                except Exception:
                    logger.exception(
                        json.dumps(
                            {"event": "worker_recovery_error"},
                            ensure_ascii=False,
                        )
                    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings.from_env()
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        run_migrations(conn)
    worker = Worker(settings=settings, isolate_jobs=True)
    logger.info(json.dumps({"event": "worker_started"}))
    worker.run_forever()


if __name__ == "__main__":
    main()
