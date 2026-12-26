from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row

from apps.api.config import Settings
from core.auth import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    hash_password,
    normalize_email,
    valid_email,
)
from core.db import run_migrations
from core.models import UserRecord
from core.repository import (
    create_user,
    delete_sessions_for_user,
    get_user_by_email,
    update_user_password,
)

EMAIL_EXISTS = "Email này đã được đăng ký."
INVALID_EMAIL = "Email không hợp lệ."
PASSWORD_TOO_SHORT = "Mật khẩu phải có ít nhất 8 ký tự."
PASSWORD_TOO_LONG = "Mật khẩu quá dài."
USER_NOT_FOUND = "Không tìm thấy người dùng."


def _validate_password(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(PASSWORD_TOO_SHORT)
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(PASSWORD_TOO_LONG)


def create_account(
    conn: psycopg.Connection[Any],
    *,
    email: str,
    password: str,
    is_admin: bool = False,
) -> UserRecord:
    normalized = normalize_email(email)
    if not valid_email(normalized):
        raise ValueError(INVALID_EMAIL)
    _validate_password(password)
    if get_user_by_email(conn, normalized) is not None:
        raise ValueError(EMAIL_EXISTS)
    user = create_user(
        conn,
        email=normalized,
        password_hash=hash_password(password),
        is_admin=is_admin,
    )
    conn.commit()
    return user


def reset_account_password(
    conn: psycopg.Connection[Any],
    *,
    email: str,
    password: str,
) -> UserRecord:
    _validate_password(password)
    normalized = normalize_email(email)
    user = get_user_by_email(conn, normalized)
    if user is None:
        raise ValueError(USER_NOT_FOUND)
    updated = update_user_password(
        conn,
        user_id=user.id,
        password_hash=hash_password(password),
    )
    delete_sessions_for_user(conn, user_id=user.id)
    conn.commit()
    if updated is None:
        raise ValueError(USER_NOT_FOUND)
    return updated


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m apps.api.accounts",
        description="Operator account management",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("create-user", "create"):
        create_parser = subparsers.add_parser(name, help="Create a user account")
        create_parser.add_argument("--email", required=True)
        create_parser.add_argument("--password", required=True)
        create_parser.add_argument("--admin", action="store_true")
    reset_parser = subparsers.add_parser("reset-password", help="Reset a password")
    reset_parser.add_argument("--email", required=True)
    reset_parser.add_argument("--password", required=True)
    return parser


def main(argv: Sequence[str] | None = None, *, database_url: str | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings.from_env()
    url = database_url or settings.database_url
    try:
        with psycopg.connect(url, row_factory=dict_row) as conn:
            run_migrations(conn)
            if args.command in {"create-user", "create"}:
                user = create_account(
                    conn,
                    email=args.email,
                    password=args.password,
                    is_admin=bool(args.admin),
                )
                print(f"Created account {user.email} (admin={user.is_admin})")
            else:
                user = reset_account_password(
                    conn,
                    email=args.email,
                    password=args.password,
                )
                print(f"Reset password for {user.email}; sessions ended")
    except (ValueError, psycopg.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
