from __future__ import annotations

import json
import logging

import psycopg
from psycopg.rows import dict_row

from apps.api.config import Settings
from core.db import run_migrations
from core.ingestion.ocr import create_default_ocr_engine
from core.ingestion.pipeline import IngestionOutcome, process_ingestion_job
from core.llm import Embedder, OpenCodeGoClient, OpenCodeGoConfig
from core.queue import JobQueue, RedisJobQueue
from core.storage import FileStorage

logger = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        *,
        settings: Settings,
        queue: JobQueue | None = None,
        storage: FileStorage | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        self._settings = settings
        self._queue: JobQueue = queue or RedisJobQueue(settings.redis_url)
        self._storage = storage or FileStorage(settings.upload_dir)
        self._embedder: Embedder = embedder or OpenCodeGoClient(OpenCodeGoConfig.from_env())
        self._ocr_engine = create_default_ocr_engine()

    def process_next_job(self, timeout: int = 1) -> IngestionOutcome | None:
        job = self._queue.dequeue(timeout=timeout)
        if job is None:
            return None
        with psycopg.connect(self._settings.database_url, row_factory=dict_row) as conn:
            return process_ingestion_job(
                conn,
                job=job,
                storage=self._storage,
                embedder=self._embedder,
                ocr_engine=self._ocr_engine,
            )

    def run_forever(self) -> None:
        while True:
            self.process_next_job(timeout=5)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings.from_env()
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        run_migrations(conn)
    worker = Worker(settings=settings)
    logger.info(json.dumps({"event": "worker_started"}))
    worker.run_forever()


if __name__ == "__main__":
    main()
