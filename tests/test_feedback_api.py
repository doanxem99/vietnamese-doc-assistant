from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient

from core.repository import create_run_log, create_workspace


def _create_workspace(client: TestClient, name: str = "Feedback workspace") -> str:
    response = client.post("/workspaces", json={"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


def _seed_run(
    db_conn: psycopg.Connection[dict[str, Any]],
    *,
    owner_user_id: UUID,
) -> tuple[UUID, UUID]:
    workspace = create_workspace(db_conn, "Feedback workspace", owner_user_id=owner_user_id)
    db_conn.commit()
    run_id = uuid4()
    create_run_log(
        db_conn,
        run_id=run_id,
        workspace_id=workspace.id,
        question="Thời hạn thanh toán là bao nhiêu ngày?",
    )
    db_conn.commit()
    return workspace.id, run_id


def test_feedback_endpoint_persists_and_updates_answer_feedback(
    api_client: TestClient,
    api_user: dict[str, Any],
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, run_id = _seed_run(db_conn, owner_user_id=UUID(api_user["id"]))

    response = api_client.post(
        f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
        json={"rating": 1, "note": "  Hữu ích  "},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == str(workspace_id)
    assert data["run_id"] == str(run_id)
    assert data["rating"] == 1
    assert data["note"] == "Hữu ích"
    row = db_conn.execute(
        "SELECT id, workspace_id, run_id, rating, note FROM feedback WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row is not None
    assert str(row["workspace_id"]) == str(workspace_id)
    assert str(row["run_id"]) == str(run_id)
    assert row["rating"] == 1
    assert row["note"] == "Hữu ích"

    updated = api_client.post(
        f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
        json={"rating": -1, "note": "   "},
    )

    assert updated.status_code == 200
    updated_data = updated.json()
    assert updated_data["id"] == data["id"]
    assert updated_data["rating"] == -1
    assert updated_data["note"] is None
    count_row = db_conn.execute(
        "SELECT count(*) AS count FROM feedback WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert count_row is not None
    assert count_row["count"] == 1


def test_feedback_validation_rejects_invalid_rating_and_long_note(
    api_client: TestClient,
    api_user: dict[str, Any],
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, run_id = _seed_run(db_conn, owner_user_id=UUID(api_user["id"]))
    invalid_payloads: tuple[dict[str, Any], ...] = (
        {},
        {"rating": 0},
        {"rating": 2},
        {"rating": 1, "note": "x" * 2001},
    )

    for payload in invalid_payloads:
        response = api_client.post(
            f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
            json=payload,
        )
        assert response.status_code == 422

    count_row = db_conn.execute("SELECT count(*) AS count FROM feedback").fetchone()
    assert count_row is not None
    assert count_row["count"] == 0


def test_feedback_cannot_cross_workspace_or_use_missing_run(
    api_client: TestClient,
    api_user: dict[str, Any],
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    owner_user_id = UUID(api_user["id"])
    workspace_id, run_id = _seed_run(db_conn, owner_user_id=owner_user_id)
    other_workspace = create_workspace(db_conn, "Other workspace", owner_user_id=owner_user_id)
    db_conn.commit()

    cross_workspace = api_client.post(
        f"/workspaces/{other_workspace.id}/runs/{run_id}/feedback",
        json={"rating": 1},
    )
    missing_run = api_client.post(
        f"/workspaces/{workspace_id}/runs/{uuid4()}/feedback",
        json={"rating": 1},
    )
    missing_workspace = api_client.post(
        f"/workspaces/{uuid4()}/runs/{run_id}/feedback",
        json={"rating": 1},
    )

    assert cross_workspace.status_code == 404
    assert missing_run.status_code == 404
    assert missing_workspace.status_code == 404
    count_row = db_conn.execute("SELECT count(*) AS count FROM feedback").fetchone()
    assert count_row is not None
    assert count_row["count"] == 0
