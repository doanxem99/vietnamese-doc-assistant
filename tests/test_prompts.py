from datetime import date
from typing import Any

import psycopg
import pytest

from core.agent import prompts as prompts_module
from core.agent.prompts import (
    SYSTEM_PROMPT,
    build_workspace_summary,
    clear_workspace_summary_cache,
    system_prompt_with_workspace,
)
from core.agent.verifier import REFUSAL_ANSWER
from core.repository import create_file, create_workspace, set_file_profile, set_file_status
from core.retrieval.tools import list_files as real_list_file_info


def test_system_prompt_is_compact_and_keeps_required_rules() -> None:
    assert len(SYSTEM_PROMPT) <= 1400
    assert REFUSAL_ANSWER in SYSTEM_PROMPT
    for required in (
        "12 lượt gọi công cụ",
        "search_documents một hoặc hai lần",
        "run_python một lần",
        "một chunk cho mỗi ý",
        "final_answer",
        "artifacts",
        "search_documents",
        "run_python",
        "list_files",
        "describe_table",
    ):
        assert required in SYSTEM_PROMPT


def test_system_prompt_includes_history_rule_and_vietnam_date() -> None:
    prompt = system_prompt_with_workspace(None, today=date(2026, 12, 26))
    assert "26/12/2026" in prompt
    assert "giờ Việt Nam" in prompt
    assert "Lịch sử hội thoại chỉ để hiểu câu hỏi" in prompt
    assert "dẫn chứng phải lấy từ lượt chạy này" in prompt


def test_workspace_summary_and_list_files_include_status(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    clear_workspace_summary_cache()
    workspace = create_workspace(db_conn, "Status workspace")
    ready = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="ready.pdf",
        file_type="pdf",
        size_bytes=10,
        storage_path="uploads/ready.pdf",
    )
    create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="waiting.pdf",
        file_type="pdf",
        size_bytes=10,
        storage_path="uploads/waiting.pdf",
    )
    set_file_status(db_conn, workspace_id=workspace.id, file_id=ready.id, status="ready")
    db_conn.commit()

    infos = real_list_file_info(db_conn, workspace.id)
    assert {info.name: info.status for info in infos} == {
        "ready.pdf": "ready",
        "waiting.pdf": "queued",
    }
    summary = build_workspace_summary(db_conn, workspace.id)
    assert summary is not None
    assert "ready.pdf (pdf, 0 trang) [trạng thái: ready]" in summary
    assert "waiting.pdf (pdf, 0 trang) [trạng thái: queued]" in summary


def test_workspace_summary_uses_tables_path_read_call_and_truncates_samples(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    clear_workspace_summary_cache()
    workspace = create_workspace(db_conn, "Tables summary")
    record = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="chi_phi.csv",
        file_type="csv",
        size_bytes=100,
        storage_path="uploads/chi_phi.csv",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=record.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày", "Số tiền"],
                    "dtypes": {"Ngày": "str", "Số tiền": "object"},
                    "row_count": 1,
                    "sample_rows": [{"Ngày": "x" * 200, "Số tiền": "1.000"}],
                    "detected_problems": [],
                    "table_csv_path": "uploads/tables/chi_phi_CSV.csv",
                    "clean_csv_path": None,
                }
            ]
        },
    )
    set_file_status(
        db_conn,
        workspace_id=workspace.id,
        file_id=record.id,
        status="ready",
    )
    db_conn.commit()

    summary = build_workspace_summary(db_conn, workspace.id)

    assert summary is not None
    assert "/data/tables/chi_phi_CSV.csv" in summary
    assert (
        "pd.read_csv('/data/tables/chi_phi_CSV.csv', dtype={'Ngày': str, 'Số tiền': str})"
        in summary
    )
    assert "x" * 80 in summary
    assert "x" * 81 not in summary


def test_workspace_summary_cache_hits_isolates_and_invalidates(
    db_conn: psycopg.Connection[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_workspace_summary_cache()
    workspace = create_workspace(db_conn, "Cache workspace")
    record = create_file(
        db_conn,
        workspace_id=workspace.id,
        original_name="expenses.csv",
        file_type="csv",
        size_bytes=100,
        storage_path="uploads/expenses.csv",
    )
    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=record.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày"],
                    "dtypes": {"Ngày": "str"},
                    "row_count": 1,
                    "sample_rows": [],
                    "detected_problems": [],
                }
            ]
        },
    )
    set_file_status(
        db_conn,
        workspace_id=workspace.id,
        file_id=record.id,
        status="ready",
    )
    db_conn.commit()

    calls = 0

    def counted_list_file_info(conn: Any, workspace_id: Any) -> Any:
        nonlocal calls
        calls += 1
        return real_list_file_info(conn, workspace_id)

    monkeypatch.setattr(prompts_module, "list_file_info", counted_list_file_info)

    first = build_workspace_summary(db_conn, workspace.id)
    second = build_workspace_summary(db_conn, workspace.id)
    assert first is not None
    assert second == first
    assert calls == 1

    other_workspace = create_workspace(db_conn, "Other cache workspace")
    other_record = create_file(
        db_conn,
        workspace_id=other_workspace.id,
        original_name="sales.xlsx",
        file_type="xlsx",
        size_bytes=100,
        storage_path="uploads/sales.xlsx",
    )
    set_file_profile(
        db_conn,
        workspace_id=other_workspace.id,
        file_id=other_record.id,
        profile={
            "sheets": [
                {
                    "name": "Đơn hàng",
                    "columns": ["Mã hàng"],
                    "dtypes": {"Mã hàng": "str"},
                    "row_count": 1,
                    "sample_rows": [],
                    "detected_problems": [],
                }
            ]
        },
    )
    set_file_status(
        db_conn,
        workspace_id=other_workspace.id,
        file_id=other_record.id,
        status="ready",
    )
    db_conn.commit()
    other_summary = build_workspace_summary(db_conn, other_workspace.id)
    assert other_summary is not None
    assert "sales.xlsx" in other_summary
    assert "sales.xlsx" not in first
    assert calls == 2

    set_file_profile(
        db_conn,
        workspace_id=workspace.id,
        file_id=record.id,
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": ["Ngày", "Số tiền"],
                    "dtypes": {"Ngày": "str", "Số tiền": "int64"},
                    "row_count": 1,
                    "sample_rows": [],
                    "detected_problems": [],
                }
            ]
        },
    )
    db_conn.commit()
    updated_summary = build_workspace_summary(db_conn, workspace.id)
    assert updated_summary is not None
    assert calls == 3
    assert "Số tiền" in updated_summary
    assert "Số tiền" not in first
