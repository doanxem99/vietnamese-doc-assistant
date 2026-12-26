from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import redis

INGESTION_QUEUE_KEY = "ingestion_jobs"


@dataclass(frozen=True)
class IngestionJob:
    file_id: UUID
    workspace_id: UUID


class JobQueue(Protocol):
    def enqueue(self, file_id: UUID, workspace_id: UUID) -> None: ...

    def dequeue(self, timeout: int = 5) -> IngestionJob | None: ...

    def enqueue_if_absent(self, file_id: UUID, workspace_id: UUID) -> None: ...


class RedisJobQueue:
    def __init__(self, url: str) -> None:
        # Blocking BLPOP waits up to its timeout; the client default socket timeout races it.
        self._client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=None)

    def enqueue(self, file_id: UUID, workspace_id: UUID) -> None:
        payload = json.dumps({"file_id": str(file_id), "workspace_id": str(workspace_id)})
        self._client.rpush(INGESTION_QUEUE_KEY, payload)

    def dequeue(self, timeout: int = 5) -> IngestionJob | None:
        item = self._client.blpop([INGESTION_QUEUE_KEY], timeout=timeout)
        if item is None:
            return None
        _, raw_payload = item
        payload = json.loads(raw_payload)
        return IngestionJob(
            file_id=UUID(payload["file_id"]),
            workspace_id=UUID(payload["workspace_id"]),
        )

    def contains(self, file_id: UUID | str) -> bool:
        target = str(file_id)
        for raw_payload in self._client.lrange(INGESTION_QUEUE_KEY, 0, -1):
            try:
                payload = json.loads(raw_payload)
            except (TypeError, ValueError):
                continue
            if str(payload.get("file_id")) == target:
                return True
        return False

    def enqueue_if_absent(self, file_id: UUID, workspace_id: UUID) -> None:
        if not self.contains(file_id):
            self.enqueue(file_id, workspace_id)

    def ping(self) -> bool:
        return bool(self._client.ping())

    def close(self) -> None:
        self._client.close()
