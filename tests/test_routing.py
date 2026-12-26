from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from fastapi.testclient import TestClient
from helpers import FixedEmbedder, ScriptedLLM, parse_sse, signup_user

from apps.api.config import Settings
from apps.api.main import create_app
from core.agent.routing import route_llm, route_question
from core.llm import ChatResponse, TokenUsage, ToolCall

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def test_simple_lookup_routes_to_cheap_model() -> None:
    decision = route_question(
        "Thời hạn thanh toán trong hợp đồng với khách hàng An Nhiên là bao nhiêu ngày?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert decision.difficulty == "easy"
    assert decision.model == "cheap-model"
    assert decision.score == 0
    assert decision.signals == []


def test_calculation_and_mixed_keywords_route_to_strong_model() -> None:
    for question in (
        "Doanh thu tháng nào cao nhất trong năm 2026?",
        "Áp dụng mức chiết khấu trong hợp đồng của khách hàng Bình Minh vào "
        "doanh thu quý 3/2026 thì tổng giảm giá là bao nhiêu?",
    ):
        decision = route_question(
            question,
            strong_model="strong-model",
            cheap_model="cheap-model",
        )
        assert decision.difficulty == "hard"
        assert decision.model == "strong-model"
        assert decision.score >= 2
        assert decision.signals


def test_long_question_threshold_and_complex_signals() -> None:
    long_simple = (
        "Hợp đồng cung cấp sản phẩm cho cửa hàng tạp hóa tại thành phố "
        "Hồ Chí Minh có thời hạn thanh toán bao nhiêu ngày?"
    )
    long_simple_decision = route_question(
        long_simple,
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert long_simple_decision.difficulty == "easy"
    assert long_simple_decision.score == 1

    complex_decision = route_question(
        f"{long_simple} Tính tổng số tiền phải trả?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert complex_decision.difficulty == "hard"
    assert complex_decision.model == "strong-model"
    assert "long_question" in complex_decision.signals


def test_math_symbols_route_to_strong_model() -> None:
    decision = route_question(
        "Tỷ lệ 5% của 200.000.000 là bao nhiêu?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert decision.difficulty == "hard"
    assert decision.model == "strong-model"
    assert "math_symbol" in decision.signals


def test_route_matches_keywords_as_whole_words() -> None:
    decision = route_question(
        "Vườn nhà tôi có bao nhiêu cây quýt?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert decision.difficulty == "easy"
    assert decision.score == 0
    assert decision.signals == []


def test_route_keywords_cover_ranking_and_chart_questions() -> None:
    for question in (
        "Khách hàng nào mua nhiều nhất?",
        "Tháng nào bán ít nhất?",
        "Cho tôi xem biểu đồ này.",
        "Xếp hạng các cửa hàng giúp tôi.",
    ):
        decision = route_question(
            question,
            strong_model="strong-model",
            cheap_model="cheap-model",
        )
        assert decision.difficulty == "hard", question
        assert decision.model == "strong-model"


def test_route_ignores_slash_in_dates_but_keeps_arithmetic_slash() -> None:
    date_decision = route_question(
        "Hợp đồng số 3/2026 có hiệu lực khi nào?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert date_decision.difficulty == "easy"
    assert "math_symbol" not in date_decision.signals

    arithmetic = route_question(
        "10 / 2 bằng mấy?",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert arithmetic.difficulty == "hard"
    assert "math_symbol" in arithmetic.signals


def test_route_uses_previous_question_and_current_question_together() -> None:
    decision = route_question(
        "Còn tháng 4 thì sao?",
        previous_question="Tính tổng doanh thu tháng 3",
        strong_model="strong-model",
        cheap_model="cheap-model",
    )
    assert decision.difficulty == "hard"
    assert decision.model == "strong-model"
    assert any(signal.startswith("keyword:") for signal in decision.signals)

    follow_up = ScriptedLLM([], chat_model="strong-model", cheap_model="cheap-model")
    routed_llm, routed_decision = route_llm(
        follow_up,
        "Còn tháng 4 thì sao?",
        previous_question="Tính tổng doanh thu tháng 3",
    )
    assert routed_decision is not None
    assert routed_decision.model == "strong-model"
    follow_up.responses.append(ChatResponse(content="ok"))
    routed_llm.chat([])
    assert follow_up.models == ["strong-model"]


def test_route_llm_pins_cheap_or_strong_model_for_provider() -> None:
    easy = ScriptedLLM([], chat_model="strong-model", cheap_model="cheap-model")
    easy_llm, easy_decision = route_llm(easy, "Chính sách đổi trả hàng như thế nào?")
    assert easy_decision is not None
    assert easy_decision.model == "cheap-model"
    easy.responses.append(ChatResponse(content="ok"))
    easy_llm.chat([])
    assert easy.models == ["cheap-model"]

    hard = ScriptedLLM([], chat_model="strong-model", cheap_model="cheap-model")
    hard_llm, hard_decision = route_llm(hard, "Tính tổng doanh thu quý 3/2026?")
    assert hard_decision is not None
    assert hard_decision.model == "strong-model"
    hard.responses.append(ChatResponse(content="ok"))
    hard_llm.chat([])
    assert hard.models == ["strong-model"]


def test_streaming_api_persists_routing_usage_and_exposes_done_fields(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    llm = ScriptedLLM(
        [
            ChatResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_final",
                        name="final_answer",
                        arguments={
                            "answer": "Không tìm thấy thông tin này trong tài liệu của bạn",
                            "citations": [],
                            "artifacts": [],
                        },
                    )
                ],
                usage=TokenUsage(
                    prompt_tokens=30,
                    completion_tokens=12,
                    total_tokens=42,
                    cost_usd=0.0012,
                ),
                model="cheap-model",
                finish_reason="tool_calls",
            )
        ],
        chat_model="strong-model",
        cheap_model="cheap-model",
    )
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(settings, llm=llm, embedder=FixedEmbedder())
    with TestClient(app) as client:
        signup_user(client, email="routing-usage@example.com")
        workspace = client.post("/workspaces", json={"name": "Routing usage"}).json()
        workspace_id = workspace["id"]
        response = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Thời hạn thanh toán là bao nhiêu ngày?"},
        )
        assert response.status_code == 200, response.text
        events = parse_sse(response.text)
        done = events[-1][1]
        assert done["total_tokens"] == 42
        assert done["cost_usd"] == 0.0012
        assert done["total_seconds"] >= 0
        assert done["model"] == "cheap-model"
        assert done["routing_decision"]["difficulty"] == "easy"
        assert done["routing_decision"]["model"] == "cheap-model"
        assert llm.models == ["cheap-model"]

        conversation_id = done["conversation_id"]
        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        messages = detail.json()["messages"]
        assistant = messages[-1]
        assert assistant["total_tokens"] == 42
        assert assistant["cost_usd"] == 0.0012
        assert assistant["total_seconds"] >= 0
        assert assistant["model"] == "cheap-model"
        assert assistant["routing_decision"]["difficulty"] == "easy"
        assert assistant["routing_decision"]["model"] == "cheap-model"

    row = db_conn.execute(
        "SELECT model, routing_decision, total_tokens, cost_usd, total_seconds "
        "FROM run_logs WHERE workspace_id = %s",
        (UUID(workspace_id),),
    ).fetchone()
    assert row is not None
    assert row["model"] == "cheap-model"
    assert row["routing_decision"]["difficulty"] == "easy"
    assert row["total_tokens"] == 42
    assert row["cost_usd"] == 0.0012
    assert row["total_seconds"] >= 0
