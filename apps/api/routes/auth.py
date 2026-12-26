from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from apps.api.config import Settings
from apps.api.dependencies import get_current_user, get_db, get_rate_limiter, get_settings
from apps.api.limits import (
    LOGIN_RATE_LIMIT_MESSAGE,
    SIGNUP_RATE_LIMIT_MESSAGE,
    RateLimiter,
    client_ip,
)
from core.auth import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    SESSION_COOKIE_NAME,
    SESSION_TTL,
    hash_password,
    hash_session_token,
    new_session_token,
    normalize_email,
    valid_email,
    verify_password,
)
from core.models import User, UserRecord
from core.repository import (
    create_session,
    create_user,
    delete_session,
    delete_user_account,
    get_user_by_email,
)
from core.sandbox.runner import clear_sandbox_staging
from core.storage import FileStorage

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_EXISTS = "Email này đã được đăng ký."
INVALID_EMAIL = "Email không hợp lệ."
PASSWORD_TOO_SHORT = "Mật khẩu phải có ít nhất 8 ký tự."
PASSWORD_TOO_LONG = "Mật khẩu quá dài."
INVALID_CREDENTIALS = "Email hoặc mật khẩu không đúng."
SIGNUP_CLOSED_MESSAGE = "Chức năng đăng ký đã đóng. Vui lòng liên hệ quản trị viên."

_DUMMY_PASSWORD_HASH = hash_password("vda-dummy-password")


class AuthCredentials(BaseModel):
    email: str
    password: str


def _public_user(user: UserRecord) -> User:
    return User(
        id=user.id,
        email=user.email,
        is_admin=user.is_admin,
        created_at=user.created_at,
    )


def _session_cookie_settings(settings: Settings) -> dict[str, Any]:
    return {
        "key": SESSION_COOKIE_NAME,
        "path": "/",
        "secure": settings.session_cookie_secure,
        "httponly": True,
        "samesite": "lax",
    }


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        **_session_cookie_settings(settings),
        value=token,
        max_age=int(SESSION_TTL.total_seconds()),
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(**_session_cookie_settings(settings))


def _start_session(
    db: psycopg.Connection[Any],
    *,
    user: UserRecord,
    settings: Settings,
    response: Response,
) -> None:
    token = new_session_token()
    create_session(
        db,
        user_id=user.id,
        token_hash=hash_session_token(token),
        expires_at=datetime.now(UTC) + SESSION_TTL,
    )
    db.commit()
    _set_session_cookie(response, token, settings)


@router.post("/signup", response_model=User, status_code=status.HTTP_201_CREATED)
def signup_endpoint(
    payload: AuthCredentials,
    response: Response,
    request: Request,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> User:
    if not settings.signup_enabled:
        raise HTTPException(status_code=403, detail=SIGNUP_CLOSED_MESSAGE)
    email = normalize_email(payload.email)
    if not valid_email(email):
        raise HTTPException(status_code=400, detail=INVALID_EMAIL)
    if len(payload.password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status_code=400, detail=PASSWORD_TOO_SHORT)
    if len(payload.password) > PASSWORD_MAX_LENGTH:
        raise HTTPException(status_code=400, detail=PASSWORD_TOO_LONG)
    if get_user_by_email(db, email) is not None:
        raise HTTPException(status_code=409, detail=EMAIL_EXISTS)
    ip = client_ip(request, settings.trusted_proxy_ips)
    if not limiter.allow(
        f"vda:rate:signup:{ip}",
        limit=settings.signup_rate_limit,
        window_seconds=settings.signup_rate_window_seconds,
    ):
        raise HTTPException(
            status_code=429,
            detail=SIGNUP_RATE_LIMIT_MESSAGE,
            headers={"Retry-After": str(settings.signup_rate_window_seconds)},
        )
    try:
        user = create_user(db, email=email, password_hash=hash_password(payload.password))
    except psycopg.errors.UniqueViolation as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=EMAIL_EXISTS) from exc
    _start_session(db, user=user, settings=settings, response=response)
    return _public_user(user)


@router.post("/login", response_model=User)
def login_endpoint(
    payload: AuthCredentials,
    response: Response,
    request: Request,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> User:
    ip = client_ip(request, settings.trusted_proxy_ips)
    login_key = f"vda:rate:login:{ip}"
    if not limiter.allow(
        login_key,
        limit=settings.login_rate_limit,
        window_seconds=settings.login_rate_window_seconds,
    ):
        raise HTTPException(
            status_code=429,
            detail=LOGIN_RATE_LIMIT_MESSAGE,
            headers={"Retry-After": str(settings.login_rate_window_seconds)},
        )
    normalized = normalize_email(payload.email)
    user = get_user_by_email(db, normalized) if normalized else None
    stored_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_ok = verify_password(payload.password, stored_hash)
    if user is None or not password_ok:
        raise HTTPException(status_code=401, detail=INVALID_CREDENTIALS)
    _start_session(db, user=user, settings=settings, response=response)
    return _public_user(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_endpoint(
    request: Request,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        delete_session(db, hash_session_token(token))
        db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_session_cookie(response, settings)
    return response


@router.get("/me", response_model=User)
def me_endpoint(
    current_user: Annotated[UserRecord, Depends(get_current_user)],
) -> User:
    return _public_user(current_user)


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account_endpoint(
    current_user: Annotated[UserRecord, Depends(get_current_user)],
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    workspace_ids = delete_user_account(db, user_id=current_user.id)
    try:
        upload_storage = FileStorage(settings.upload_dir)
        artifact_storage = FileStorage(settings.artifact_root)
        for workspace_id in workspace_ids:
            upload_storage.delete_workspace(workspace_id)
            artifact_storage.delete_workspace(workspace_id)
        clear_sandbox_staging(settings.artifact_root)
    except (OSError, ValueError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Không thể xóa toàn bộ dữ liệu. Vui lòng thử lại.",
        ) from exc
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_session_cookie(response, settings)
    return response
