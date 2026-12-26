from __future__ import annotations

import asyncio
import contextlib
import os
import threading
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from helpers import FixedEmbedder, ScriptedLLM, signup_user, tool_response

from apps.api.accounts import create_account, main, reset_account_password
from apps.api.config import Settings
from apps.api.limits import (
    DAILY_QUESTION_LIMIT_MESSAGE,
    DEFAULT_LOGIN_RATE_LIMIT,
    DEFAULT_SIGNUP_RATE_LIMIT,
    LOGIN_RATE_LIMIT_MESSAGE,
    MAX_RUNNING_QUESTIONS_PER_USER,
    MAX_RUNNING_QUESTIONS_TOTAL,
    RUNNING_TOTAL_LIMIT_MESSAGE,
    RUNNING_USER_LIMIT_MESSAGE,
    SIGNUP_RATE_LIMIT_MESSAGE,
    RateLimiter,
)
from apps.api.main import create_app
from apps.api.routes.auth import SIGNUP_CLOSED_MESSAGE
from apps.api.routes.workspaces import QUESTION_TOO_LONG_MESSAGE
from core.agent.verifier import REFUSAL_ANSWER
from core.auth import AUTH_REQUIRED_MESSAGE, SESSION_COOKIE_NAME, verify_password
from core.repository import get_user_by_email

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": TEST_DATABASE_URL,
        "redis_url": TEST_REDIS_URL,
        "upload_dir": tmp_path / "uploads",
        "artifact_root": tmp_path / "artifacts",
    }
    values.update(overrides)
    return Settings(**values)


def _refusal_response() -> Any:
    return tool_response(
        "final_answer",
        {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
    )


def _session_count(conn: psycopg.Connection[dict[str, Any]], user_id: Any) -> int:
    row = conn.execute(
        "SELECT count(*) AS count FROM sessions WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    assert row is not None
    return int(row["count"])


def test_settings_from_env_reads_signup_and_proxy_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SIGNUP_ENABLED", "false")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "172.30.0.10")
    monkeypatch.setenv("QUESTION_DAILY_LIMIT", "2")
    settings = Settings.from_env()
    assert settings.signup_enabled is False
    assert settings.trusted_proxy_ips == ["172.30.0.10"]
    assert settings.question_daily_limit == 2


def test_signup_closed_operator_create_and_password_reset_ends_sessions(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del redis_client
    settings = _settings(tmp_path, signup_enabled=False)
    with TestClient(create_app(settings)) as client:
        refused = client.post(
            "/auth/signup",
            json={"email": "closed@example.com", "password": "mat-khau-du-8"},
        )
        assert refused.status_code == 403
        assert refused.json()["detail"] == SIGNUP_CLOSED_MESSAGE
        assert get_user_by_email(db_conn, "closed@example.com") is None

        created = create_account(
            db_conn,
            email="operator@example.com",
            password="mat-khau-du-8",
        )
        assert created.email == "operator@example.com"
        login = client.post(
            "/auth/login",
            json={"email": "operator@example.com", "password": "mat-khau-du-8"},
        )
        assert login.status_code == 200
        assert client.get("/auth/me").status_code == 200
        old_token = client.cookies.get(SESSION_COOKIE_NAME)
        assert old_token
        assert _session_count(db_conn, created.id) == 1

        reset_user = reset_account_password(
            db_conn,
            email="operator@example.com",
            password="mat-khau-moi-9",
        )
        assert reset_user.id == created.id
        assert _session_count(db_conn, created.id) == 0
        assert client.get("/auth/me").status_code == 401
        old_login = client.post(
            "/auth/login",
            json={"email": "operator@example.com", "password": "mat-khau-du-8"},
        )
        assert old_login.status_code == 401
        new_login = client.post(
            "/auth/login",
            json={"email": "operator@example.com", "password": "mat-khau-moi-9"},
        )
        assert new_login.status_code == 200
        assert client.get("/auth/me").status_code == 200


def test_accounts_cli_creates_user_and_resets_password(
    db_conn: psycopg.Connection[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
    redis_client: Any,
) -> None:
    del redis_client
    assert (
        main(
            [
                "create-user",
                "--email",
                "cli@example.com",
                "--password",
                "mat-khau-du-8",
                "--admin",
            ],
            database_url=TEST_DATABASE_URL,
        )
        == 0
    )
    user = get_user_by_email(db_conn, "cli@example.com")
    assert user is not None
    assert user.is_admin is True
    assert "Created account cli@example.com" in capsys.readouterr().out

    assert (
        main(
            [
                "reset-password",
                "--email",
                "cli@example.com",
                "--password",
                "mat-khau-moi-9",
            ],
            database_url=TEST_DATABASE_URL,
        )
        == 0
    )
    updated = get_user_by_email(db_conn, "cli@example.com")
    assert updated is not None
    assert verify_password("mat-khau-moi-9", updated.password_hash)
    assert not verify_password("mat-khau-du-8", updated.password_hash)
    assert "sessions ended" in capsys.readouterr().out
    missing = main(
        ["reset-password", "--email", "missing@example.com", "--password", "mat-khau-moi-9"],
        database_url=TEST_DATABASE_URL,
    )
    assert missing == 1


def test_auth_rate_limits_are_per_proxy_client_ip_and_clear_messages(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del redis_client
    create_account(
        db_conn,
        email="successful-login@example.com",
        password="mat-khau-du-8",
    )
    with TestClient(create_app(_settings(tmp_path))) as client:
        for _ in range(DEFAULT_LOGIN_RATE_LIMIT):
            response = client.post(
                "/auth/login",
                json={"email": "nobody@example.com", "password": "wrong-password"},
                headers={"X-Forwarded-For": "198.51.100.10"},
            )
            assert response.status_code == 401
        blocked = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong-password"},
            headers={"X-Forwarded-For": "198.51.100.10"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == LOGIN_RATE_LIMIT_MESSAGE
        spoofed = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong-password"},
            headers={"X-Forwarded-For": "203.0.113.99, 198.51.100.10"},
        )
        assert spoofed.status_code == 429
        other_client = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong-password"},
            headers={"X-Forwarded-For": "198.51.100.11"},
        )
        assert other_client.status_code == 401
        for _ in range(DEFAULT_LOGIN_RATE_LIMIT - 1):
            failed = client.post(
                "/auth/login",
                json={"email": "successful-login@example.com", "password": "wrong-password"},
                headers={"X-Forwarded-For": "198.51.100.12"},
            )
            assert failed.status_code == 401
        success = client.post(
            "/auth/login",
            json={"email": "successful-login@example.com", "password": "mat-khau-du-8"},
            headers={"X-Forwarded-For": "198.51.100.12"},
        )
        assert success.status_code == 200
        after_success_failure = client.post(
            "/auth/login",
            json={"email": "successful-login@example.com", "password": "wrong-password"},
            headers={"X-Forwarded-For": "198.51.100.12"},
        )
        assert after_success_failure.status_code == 401

        for index in range(DEFAULT_SIGNUP_RATE_LIMIT):
            response = client.post(
                "/auth/signup",
                json={
                    "email": f"signup-rate-{index}@example.com",
                    "password": "mat-khau-du-8",
                },
                headers={"X-Forwarded-For": "198.51.100.20"},
            )
            assert response.status_code == 201
        signup_blocked = client.post(
            "/auth/signup",
            json={"email": "signup-rate-over@example.com", "password": "mat-khau-du-8"},
            headers={"X-Forwarded-For": "198.51.100.20"},
        )
        assert signup_blocked.status_code == 429
        assert signup_blocked.json()["detail"] == SIGNUP_RATE_LIMIT_MESSAGE
        other_signup_client = client.post(
            "/auth/signup",
            json={"email": "signup-rate-other@example.com", "password": "mat-khau-du-8"},
            headers={"X-Forwarded-For": "198.51.100.21"},
        )
        assert other_signup_client.status_code == 201


def test_running_question_limits_and_daily_question_quota(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del redis_client
    limiter = RateLimiter(TEST_REDIS_URL)
    user_a = "user-a"
    user_b = "user-b"
    tokens: list[str] = []
    for _ in range(MAX_RUNNING_QUESTIONS_PER_USER):
        state, token = limiter.acquire_running(user_a)
        assert state == "ok"
        tokens.append(token)
    state, _ = limiter.acquire_running(user_a)
    assert state == "user_limit"
    for token in tokens:
        limiter.release_running(user_a, token)

    global_tokens: list[str] = []
    for index in range(MAX_RUNNING_QUESTIONS_TOTAL):
        state, token = limiter.acquire_running(f"global-{index}")
        assert state == "ok"
        global_tokens.append(token)
    state, _ = limiter.acquire_running("global-over")
    assert state == "global_limit"
    limiter.release_running("global-0", global_tokens[0])
    state, token = limiter.acquire_running("global-over")
    assert state == "ok"
    limiter.release_running("global-over", token)
    for index, token in enumerate(global_tokens[1:], start=1):
        limiter.release_running(f"global-{index}", token)
    del state, user_b, token
    limiter.close()


def test_question_endpoint_enforces_user_concurrency_and_daily_quota_messages(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del redis_client
    started = 0
    started_lock = threading.Lock()
    both_started = threading.Event()
    release = threading.Event()

    class BlockingLLM:
        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            model: str | None = None,
            timeout_seconds: float | None = None,
        ) -> Any:
            nonlocal started
            del messages, tools, temperature, session_id, model, timeout_seconds
            with started_lock:
                started += 1
                if started >= 2:
                    both_started.set()
            assert release.wait(5)
            return _refusal_response()

    settings = _settings(tmp_path)
    app = create_app(
        settings,
        llm=BlockingLLM(),
        embedder=FixedEmbedder(),
        sandbox_runner=None,
    )
    client0 = TestClient(app)
    client1 = TestClient(app)
    client2 = TestClient(app)
    try:
        client0.__enter__()
        client1.__enter__()
        client2.__enter__()
        user = signup_user(client0, email="limits-concurrency@example.com")
        del user
        workspace_id = client0.post("/workspaces", json={"name": "Limits"}).json()["id"]
        token = client0.cookies.get(SESSION_COOKIE_NAME)
        assert token

        results: list[Any] = []

        def ask(client: TestClient, question: str) -> None:
            results.append(
                client.post(
                    f"/workspaces/{workspace_id}/questions",
                    json={"question": question},
                    headers={"cookie": f"{SESSION_COOKIE_NAME}={token}"},
                )
            )

        threads = [
            threading.Thread(target=ask, args=(client1, "Câu hỏi đồng thời một?")),
            threading.Thread(target=ask, args=(client2, "Câu hỏi đồng thời hai?")),
        ]
        for thread in threads:
            thread.start()
        assert both_started.wait(5)
        third = client0.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Câu hỏi đồng thời ba?"},
        )
        assert third.status_code == 429
        assert third.json()["detail"] == RUNNING_USER_LIMIT_MESSAGE
        release.set()
        for thread in threads:
            thread.join(timeout=10)
        assert [response.status_code for response in results] == [200, 200]
    finally:
        release.set()
        for client in (client2, client1, client0):
            with contextlib.suppress(Exception):
                client.__exit__(None, None, None)

    class QuotaLLM:
        def __init__(self) -> None:
            self.calls = 0

        def chat(
            self,
            messages: Any,
            tools: Any = None,
            *,
            temperature: float = 0.0,
            session_id: str | None = None,
            model: str | None = None,
            timeout_seconds: float | None = None,
        ) -> Any:
            del messages, tools, temperature, session_id, model, timeout_seconds
            self.calls += 1
            return _refusal_response()

    quota_llm = QuotaLLM()
    quota_settings = _settings(tmp_path / "quota", question_daily_limit=2)
    quota_app = create_app(
        quota_settings,
        llm=quota_llm,
        embedder=FixedEmbedder(),
    )
    with TestClient(quota_app) as client:
        signup_user(client, email="limits-quota@example.com")
        workspace_id = client.post("/workspaces", json={"name": "Quota"}).json()["id"]
        for index in range(2):
            answer = client.post(
                f"/workspaces/{workspace_id}/questions",
                json={"question": f"Câu hỏi quota {index}?"},
            )
            assert answer.status_code == 200, answer.text
        blocked = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Câu hỏi quota thứ ba?"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == DAILY_QUESTION_LIMIT_MESSAGE
        assert quota_llm.calls == 2


def test_question_endpoint_returns_429_for_global_running_limit_message(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del db_conn, redis_client
    limiter = RateLimiter(TEST_REDIS_URL)
    tokens: list[str] = []
    try:
        for index in range(MAX_RUNNING_QUESTIONS_TOTAL):
            state, token = limiter.acquire_running(f"occupied-{index}")
            assert state == "ok"
            tokens.append(token)
        with TestClient(create_app(_settings(tmp_path), llm=ScriptedLLM([]))) as client:
            signup_user(client, email="limits-global@example.com")
            workspace_id = client.post("/workspaces", json={"name": "Global"}).json()["id"]
            blocked = client.post(
                f"/workspaces/{workspace_id}/questions",
                json={"question": "Câu hỏi khi hệ thống đầy?"},
            )
            assert blocked.status_code == 429
            assert blocked.json()["detail"] == RUNNING_TOTAL_LIMIT_MESSAGE
    finally:
        for index, token in enumerate(tokens):
            limiter.release_running(f"occupied-{index}", token)
        limiter.close()


def test_question_length_limit(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del db_conn, redis_client
    with TestClient(create_app(_settings(tmp_path), llm=ScriptedLLM([]))) as client:
        signup_user(client, email="limits-question@example.com")
        workspace_id = client.post("/workspaces", json={"name": "Limits"}).json()["id"]
        too_long = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "a" * 4001},
        )
        assert too_long.status_code == 422
        assert QUESTION_TOO_LONG_MESSAGE in too_long.text
        assert too_long.json()


def test_middleware_rejects_missing_session_and_oversized_length_before_body(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
    redis_client: Any,
) -> None:
    del db_conn, redis_client
    settings = _settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        signup_user(client, email="limits-middleware@example.com")
        workspace_id = client.post("/workspaces", json={"name": "Middleware"}).json()["id"]
        token = client.cookies.get(SESSION_COOKIE_NAME)
        assert token
        auth_header = [(b"cookie", f"{SESSION_COOKIE_NAME}={token}".encode())]

        received_missing: list[bool] = []
        responses: list[dict[str, Any]] = []

        async def receive_missing() -> dict[str, Any]:
            received_missing.append(True)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send_missing(message: MutableMapping[str, Any]) -> None:
            responses.append(dict(message))

        scope_missing: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": f"/workspaces/{workspace_id}/files",
            "raw_path": f"/workspaces/{workspace_id}/files".encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"content-length", str(settings.max_request_bytes + 1).encode()),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        asyncio.run(app(scope_missing, receive_missing, send_missing))
        assert received_missing == []
        assert responses[0]["status"] == 401
        assert AUTH_REQUIRED_MESSAGE.encode("utf-8") in responses[1]["body"]

        received_auth: list[bool] = []

        async def receive_auth() -> dict[str, Any]:
            received_auth.append(True)
            return {"type": "http.request", "body": b"", "more_body": False}

        responses_auth: list[dict[str, Any]] = []

        async def send_auth(message: MutableMapping[str, Any]) -> None:
            responses_auth.append(dict(message))

        scope_auth = {
            **scope_missing,
            "headers": auth_header
            + [(b"content-length", str(settings.max_request_bytes + 1).encode())],
        }
        asyncio.run(app(scope_auth, receive_auth, send_auth))
        assert received_auth == []
        assert responses_auth[0]["status"] == 413
        assert b"25 MB" in responses_auth[1]["body"]

        client.cookies.clear()
        upload_dir = settings.upload_dir
        missing_upload = client.post(
            f"/workspaces/{workspace_id}/files",
            files={"file": ("big.pdf", b"%PDF-1.4\n" + b"x" * 1024, "application/pdf")},
        )
        assert missing_upload.status_code == 401
        assert not upload_dir.exists() or not any(upload_dir.rglob("*"))
        client.cookies.set(SESSION_COOKIE_NAME, token)
        too_large_header = client.post(
            f"/workspaces/{workspace_id}/files",
            headers={"Content-Length": str(settings.max_request_bytes + 1)},
            content=b"small",
        )
        assert too_large_header.status_code == 413
        assert not upload_dir.exists() or not any(upload_dir.rglob("*"))
