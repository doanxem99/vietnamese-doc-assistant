from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

DEFAULT_TEST_PASSWORD = "mat-khau-du-8"


def signup_user(
    client: TestClient,
    *,
    email: str,
    password: str = DEFAULT_TEST_PASSWORD,
) -> dict[str, Any]:
    response = client.post(
        "/auth/signup",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data


def login_user(
    client: TestClient,
    *,
    email: str,
    password: str = DEFAULT_TEST_PASSWORD,
) -> dict[str, Any]:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data
