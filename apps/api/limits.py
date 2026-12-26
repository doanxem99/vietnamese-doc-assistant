from __future__ import annotations

import ipaddress
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import redis
from fastapi import Request

MAX_RUNNING_QUESTIONS_PER_USER = 2
MAX_RUNNING_QUESTIONS_TOTAL = 20
RUNNING_SLOT_TTL_SECONDS = 300
AUTH_RATE_WINDOW_SECONDS = 15 * 60
SIGNUP_RATE_WINDOW_SECONDS = 60 * 60
DEFAULT_LOGIN_RATE_LIMIT = 10
DEFAULT_SIGNUP_RATE_LIMIT = 10
DEFAULT_QUESTION_DAILY_LIMIT = 30
DEFAULT_REQUEST_MAX_BYTES = 25 * 1024 * 1024

LOGIN_RATE_LIMIT_MESSAGE = "Quá nhiều lần đăng nhập. Vui lòng thử lại sau ít phút."
SIGNUP_RATE_LIMIT_MESSAGE = "Quá nhiều lần đăng ký. Vui lòng thử lại sau."
DAILY_QUESTION_LIMIT_MESSAGE = (
    "Bạn đã đạt giới hạn số câu hỏi trong ngày. Vui lòng thử lại vào ngày mai."
)
RUNNING_USER_LIMIT_MESSAGE = (
    f"Bạn chỉ có thể chạy tối đa {MAX_RUNNING_QUESTIONS_PER_USER} câu hỏi cùng lúc. "
    "Vui lòng chờ câu trả lời trước hoàn tất."
)
RUNNING_TOTAL_LIMIT_MESSAGE = (
    f"Hệ thống đang xử lý tối đa {MAX_RUNNING_QUESTIONS_TOTAL} câu hỏi cùng lúc. "
    "Vui lòng thử lại sau."
)

_ALLOW_SCRIPT = """
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
local limit = tonumber(ARGV[1])
if current >= limit then
    return 0
end
local next_value = redis.call('INCR', KEYS[1])
if next_value == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
return 1
"""

_ACQUIRE_RUNNING_SCRIPT = """
local now = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local user_limit = tonumber(ARGV[3])
local total_limit = tonumber(ARGV[4])
local cutoff = now - ttl
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', cutoff)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', cutoff)
if redis.call('ZCARD', KEYS[1]) >= user_limit then
    return 'user_limit'
end
if redis.call('ZCARD', KEYS[2]) >= total_limit then
    return 'global_limit'
end
redis.call('ZADD', KEYS[1], now, ARGV[5])
redis.call('ZADD', KEYS[2], now, ARGV[5])
redis.call('EXPIRE', KEYS[1], ttl * 2)
redis.call('EXPIRE', KEYS[2], ttl * 2)
return 'ok'
"""

_RELEASE_RUNNING_SCRIPT = """
redis.call('ZREM', KEYS[1], ARGV[1])
redis.call('ZREM', KEYS[2], ARGV[1])
return 1
"""


def client_ip(request: Request, trusted_proxy_ips: Sequence[str]) -> str:
    peer = request.client.host if request.client and request.client.host else "unknown"
    if peer not in trusted_proxy_ips:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    for raw in forwarded.split(","):
        candidate = raw.strip()
        if not candidate:
            continue
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return peer


class RateLimiter:
    def __init__(self, redis_url: str) -> None:
        self._client: redis.Redis = redis.Redis.from_url(redis_url, decode_responses=True)
        self._allow_script = self._client.register_script(_ALLOW_SCRIPT)
        self._acquire_running_script = self._client.register_script(_ACQUIRE_RUNNING_SCRIPT)
        self._release_running_script = self._client.register_script(_RELEASE_RUNNING_SCRIPT)

    def count(self, key: str) -> int:
        raw = self._client.get(key)
        if raw is None:
            return 0
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 0

    def allow(self, key: str, *, limit: int, window_seconds: int) -> bool:
        if limit <= 0:
            return False
        result = self._allow_script(keys=[key], args=[limit, max(1, window_seconds)])
        return bool(int(result))

    def consume_daily_question(self, user_id: UUID | str, *, limit: int) -> bool:
        now = datetime.now(UTC)
        key = f"vda:daily:questions:{user_id}:{now.date().isoformat()}"
        tomorrow = datetime(now.year, now.month, now.day, tzinfo=UTC) + timedelta(days=1)
        ttl = max(60, int((tomorrow - now).total_seconds()) + 60)
        return self.allow(key, limit=limit, window_seconds=ttl)

    def acquire_running(
        self, user_id: UUID | str
    ) -> tuple[Literal["ok", "user_limit", "global_limit"], str]:
        token = uuid.uuid4().hex
        result = self._acquire_running_script(
            keys=[f"vda:running:user:{user_id}", "vda:running:all"],
            args=[
                time.time(),
                RUNNING_SLOT_TTL_SECONDS,
                MAX_RUNNING_QUESTIONS_PER_USER,
                MAX_RUNNING_QUESTIONS_TOTAL,
                token,
            ],
        )
        status = str(result)
        if status == "user_limit":
            return "user_limit", token
        if status == "global_limit":
            return "global_limit", token
        return "ok", token

    def release_running(self, user_id: UUID | str, token: str) -> None:
        self._release_running_script(
            keys=[f"vda:running:user:{user_id}", "vda:running:all"],
            args=[token],
        )

    def close(self) -> None:
        self._client.close()
