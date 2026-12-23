from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.main import create_app
from core.auth import hash_session_token

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def _client(tmp_path: Path, *, secure: bool = False) -> TestClient:
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
        session_cookie_secure=secure,
    )
    return TestClient(create_app(settings))


def test_signup_sets_session_cookie_and_me_returns_public_user(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        response = client.post(
            "/auth/signup",
            json={"email": "  NewUser@Example.COM ", "password": "mat-khau-du-8"},
        )
        assert response.status_code == 201
        user = response.json()
        assert user["email"] == "newuser@example.com"
        assert user["is_admin"] is False
        assert "password_hash" not in user
        assert "password" not in user

        cookie = response.headers["set-cookie"]
        assert "vda_session=" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=lax" in cookie
        assert "Path=/" in cookie
        assert "Secure" not in cookie

        token = client.cookies.get("vda_session")
        assert token is not None
        row = db_conn.execute(
            "SELECT password_hash FROM users WHERE email = %s",
            ("newuser@example.com",),
        ).fetchone()
        assert row is not None
        assert row["password_hash"].startswith("scrypt$")
        assert row["password_hash"] != "mat-khau-du-8"
        session = db_conn.execute(
            "SELECT token_hash FROM sessions WHERE user_id = %s",
            (user["id"],),
        ).fetchone()
        assert session is not None
        assert session["token_hash"] == hash_session_token(token)
        assert session["token_hash"] != token

        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["id"] == user["id"]


def test_signup_validates_email_password_and_duplicate_case_insensitively(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    del db_conn
    with _client(tmp_path) as client:
        invalid_email = client.post(
            "/auth/signup",
            json={"email": "not-an-email", "password": "mat-khau-du-8"},
        )
        short_password = client.post(
            "/auth/signup",
            json={"email": "short@example.com", "password": "1234567"},
        )
        first = client.post(
            "/auth/signup",
            json={"email": "dup@example.com", "password": "mat-khau-du-8"},
        )
        duplicate = client.post(
            "/auth/signup",
            json={"email": "DUP@example.com", "password": "mat-khau-du-8"},
        )

        assert invalid_email.status_code == 400
        assert invalid_email.json()["detail"] == "Email không hợp lệ."
        assert short_password.status_code == 400
        assert short_password.json()["detail"] == "Mật khẩu phải có ít nhất 8 ký tự."
        assert first.status_code == 201
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "Email này đã được đăng ký."


def test_login_wrong_and_correct_then_logout_deletes_session(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        signup = client.post(
            "/auth/signup",
            json={"email": "login@example.com", "password": "mat-khau-du-8"},
        )
        assert signup.status_code == 201
        client.cookies.clear()
        session_count_before = db_conn.execute("SELECT count(*) AS count FROM sessions").fetchone()
        assert session_count_before is not None
        assert session_count_before["count"] == 1

        wrong = client.post(
            "/auth/login",
            json={"email": "login@example.com", "password": "wrong-password"},
        )
        assert wrong.status_code == 401
        assert wrong.json()["detail"] == "Email hoặc mật khẩu không đúng."
        assert client.get("/auth/me").status_code == 401

        login = client.post(
            "/auth/login",
            json={"email": "LOGIN@example.com", "password": "mat-khau-du-8"},
        )
        assert login.status_code == 200
        assert login.json()["email"] == "login@example.com"
        assert client.get("/auth/me").status_code == 200
        token = client.cookies.get("vda_session")
        assert token is not None
        session_row = db_conn.execute(
            "SELECT count(*) AS count FROM sessions WHERE token_hash = %s",
            (hash_session_token(token),),
        ).fetchone()
        assert session_row is not None
        assert session_row["count"] == 1

        logout = client.post("/auth/logout")
        assert logout.status_code == 204
        assert "vda_session=" in logout.headers["set-cookie"]
        logged_out_row = db_conn.execute(
            "SELECT count(*) AS count FROM sessions WHERE token_hash = %s",
            (hash_session_token(token),),
        ).fetchone()
        assert logged_out_row is not None
        assert logged_out_row["count"] == 0
        assert client.get("/auth/me").status_code == 401


def test_me_requires_session_and_secure_cookie_flag(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    del db_conn
    with _client(tmp_path) as client:
        response = client.get("/auth/me")
        assert response.status_code == 401
        assert response.json()["detail"] == "Bạn cần đăng nhập để tiếp tục."

    with _client(tmp_path, secure=True) as secure_client:
        signup = secure_client.post(
            "/auth/signup",
            json={"email": "secure@example.com", "password": "mat-khau-du-8"},
        )
        assert signup.status_code == 201
        assert "Secure" in signup.headers["set-cookie"]


def test_cors_allows_credentials_for_configured_origin(
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        response = client.options(
            "/workspaces",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["access-control-allow-credentials"] == "true"
