from __future__ import annotations

from starlette.datastructures import Headers
from starlette.requests import cookie_parser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from apps.api.config import Settings
from core.auth import AUTH_REQUIRED_MESSAGE, SESSION_COOKIE_NAME

REQUEST_TOO_LARGE_MESSAGE = "Kích thước yêu cầu vượt quá giới hạn 25 MB"
_PUBLIC_PATHS = {
    "/health",
    "/docs",
    "/docs/oauth2-redirect",
    "/openapi.json",
    "/redoc",
    "/auth/signup",
    "/auth/login",
    "/auth/logout",
}


def _is_public_path(path: str) -> bool:
    return path in _PUBLIC_PATHS or path.startswith("/docs/")


async def _reject(
    scope: Scope,
    receive: Receive,
    send: Send,
    *,
    status_code: int,
    detail: str,
) -> None:
    response = JSONResponse(status_code=status_code, content={"detail": detail})
    await response(scope, receive, send)


class RequestGuardMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        path = str(scope.get("path", ""))
        method = str(scope.get("method", "GET"))
        if method != "OPTIONS":
            if not _is_public_path(path):
                token = cookie_parser(headers.get("cookie", "")).get(SESSION_COOKIE_NAME)
                if not token:
                    await _reject(
                        scope,
                        receive,
                        send,
                        status_code=401,
                        detail=AUTH_REQUIRED_MESSAGE,
                    )
                    return
            content_length = headers.get("content-length")
            if content_length is not None:
                try:
                    length = int(content_length)
                except ValueError:
                    length = -1
                if length > self.settings.max_request_bytes:
                    await _reject(
                        scope,
                        receive,
                        send,
                        status_code=413,
                        detail=REQUEST_TOO_LARGE_MESSAGE,
                    )
                    return
        await self.app(scope, receive, send)
