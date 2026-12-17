import os

import redis

from core.queue import RedisJobQueue

TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def test_dequeue_returns_none_after_blocking_timeout(redis_client: redis.Redis) -> None:
    del redis_client
    queue = RedisJobQueue(TEST_REDIS_URL)
    try:
        assert queue.dequeue(timeout=5) is None
    finally:
        queue.close()
