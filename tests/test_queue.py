import os
from uuid import UUID

import redis

from core.queue import RedisJobQueue

TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def test_dequeue_returns_none_after_blocking_timeout(redis_client: redis.Redis) -> None:
    queue = RedisJobQueue(TEST_REDIS_URL)
    try:
        queue.enqueue_if_absent(UUID(int=1), UUID(int=2))
        queue.enqueue_if_absent(UUID(int=1), UUID(int=2))
        assert redis_client.llen("ingestion_jobs") == 1
        job = queue.dequeue(timeout=1)
        assert job is not None
        assert str(job.file_id) == str(UUID(int=1))
        assert queue.dequeue(timeout=1) is None
    finally:
        queue.close()
