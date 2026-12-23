from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import psycopg
from fastapi.testclient import TestClient
from helpers import login_user, signup_user

from apps.api.config import Settings
from apps.api.main import create_app

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def _write_report(
    directory: Path,
    name: str,
    *,
    generated_at: str,
    commit: str,
    accuracy: float,
    citation: float,
    refusal: float,
    stability: float,
    tokens: float,
    latency: float,
) -> None:
    target = directory / name / "report.json"
    target.parent.mkdir(parents=True)
    target.write_text(
        json.dumps(
            {
                "generated_at": generated_at,
                "commit": commit,
                "provider": "opencode-go",
                "split": "dev",
                "question_count": 45,
                "runs_per_question": 3,
                "metrics": {
                    "accuracy": accuracy,
                    "citation_correctness": citation,
                    "refusal_accuracy": refusal,
                    "stability": stability,
                    "average_tokens_per_question": tokens,
                    "median_latency_seconds": latency,
                    "total_tokens": 675252,
                    "total_cost_usd": 0.0,
                    "question_count": 45,
                    "run_count": 135,
                },
            }
        ),
        encoding="utf-8",
    )


def _settings(tmp_path: Path, reports_dir: Path) -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
        eval_reports_dir=reports_dir,
    )


def test_admin_evaluation_runs_aggregates_and_authorizes(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    reports = tmp_path / "reports"
    _write_report(
        reports,
        "run-old",
        generated_at="2026-12-20T10:00:00Z",
        commit="aaa111",
        accuracy=0.8,
        citation=0.9,
        refusal=1.0,
        stability=0.7,
        tokens=10000.0,
        latency=10.0,
    )
    _write_report(
        reports,
        "run-new",
        generated_at="2026-12-23T10:00:00Z",
        commit="bbb222",
        accuracy=1.0,
        citation=1.0,
        refusal=1.0,
        stability=0.9,
        tokens=20000.0,
        latency=20.0,
    )
    with TestClient(create_app(_settings(tmp_path, reports))) as client:
        admin = signup_user(client, email="admin-dashboard@example.com")
        db_conn.execute(
            "UPDATE users SET is_admin = true WHERE id = %s",
            (admin["id"],),
        )
        db_conn.commit()

        response = client.get("/admin/evaluation-runs")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["run_count"] == 2
        assert [run["run_id"] for run in data["runs"]] == ["run-new", "run-old"]
        newest = data["runs"][0]
        assert newest["commit"] == "bbb222"
        assert newest["generated_at"].startswith("2026-12-23T10:00:00")
        assert newest["accuracy"] == 1.0
        assert newest["citation_correctness"] == 1.0
        assert newest["refusal_accuracy"] == 1.0
        assert newest["stability"] == 0.9
        assert newest["average_tokens_per_question"] == 20000.0
        assert newest["median_latency_seconds"] == 20.0
        assert newest["total_tokens"] == 675252
        averages = data["averages"]
        assert averages["run_count"] == 2
        assert averages["accuracy"] == 0.9
        assert averages["citation_correctness"] == 0.95
        assert averages["stability"] == 0.8
        assert averages["average_tokens_per_question"] == 15000.0

        assert client.post("/auth/logout").status_code == 204
        unauth = client.get("/admin/evaluation-runs")
        assert unauth.status_code == 401

        signup_user(client, email="normal-dashboard@example.com")
        non_admin = client.get("/admin/evaluation-runs")
        assert non_admin.status_code == 403
        assert non_admin.json()["detail"] == "Bạn không có quyền truy cập trang quản trị."

        assert client.post("/auth/logout").status_code == 204
        login_user(client, email="admin-dashboard@example.com")
        assert client.get("/admin/evaluation-runs").status_code == 200


def test_admin_evaluation_runs_empty_state(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    with TestClient(create_app(_settings(tmp_path, tmp_path / "missing"))) as client:
        admin = signup_user(client, email="admin-empty@example.com")
        db_conn.execute(
            "UPDATE users SET is_admin = true WHERE id = %s",
            (admin["id"],),
        )
        db_conn.commit()
        response = client.get("/admin/evaluation-runs")

    assert response.status_code == 200
    assert response.json() == {"run_count": 0, "runs": [], "averages": None}
