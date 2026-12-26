from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVACY_PAGE = ROOT / "apps" / "web" / "app" / "privacy" / "page.tsx"
ACCOUNT_PAGE = ROOT / "apps" / "web" / "app" / "account" / "page.tsx"
SIDEBAR = ROOT / "apps" / "web" / "components" / "WorkspaceSidebar.tsx"


def test_privacy_page_names_storage_and_model_provider() -> None:
    content = PRIVACY_PAGE.read_text(encoding="utf-8")

    for required in (
        "PostgreSQL",
        "pgvector",
        "/data/uploads",
        "/data/artifacts",
        "OpenCode Go",
        "OPENCODE_BASE_URL",
        "LLM_MODEL",
        "CHEAP_LLM_MODEL",
        "EMBEDDING_MODEL",
        "deepseek-v4.1-flash",
        "hy4-flash",
        "text-embedding-3-small",
    ):
        assert required in content


def test_privacy_page_is_plain_language_with_retention_and_technical_details_last() -> None:
    content = PRIVACY_PAGE.read_text(encoding="utf-8")

    for required in (
        "Ứng dụng lưu những gì?",
        "Ai nhận nội dung của bạn?",
        "nhà cung cấp AI bên ngoài",
        "OpenCode Go",
        "Dữ liệu được giữ bao lâu?",
        "14 ngày",
        "BACKUP_RETENTION_DAYS",
        "sao chép chúng sang máy khác",
        "xóa lại tài khoản đó",
        "Chi tiết kỹ thuật cho quản trị viên",
    ):
        assert required in content
    assert content.index("Chi tiết kỹ thuật cho quản trị viên") > content.index(
        "Dữ liệu được giữ bao lâu?"
    )


def test_account_delete_dialog_and_upload_notice_disclose_retention_and_provider() -> None:
    account = ACCOUNT_PAGE.read_text(encoding="utf-8")
    sidebar = SIDEBAR.read_text(encoding="utf-8")

    assert "14 ngày" in account
    assert "sao lưu" in account
    assert "xóa lại tài khoản" in account
    assert "nhà cung cấp AI bên ngoài" in sidebar
    assert 'href="/privacy"' in sidebar
    assert "Chính sách dữ liệu" in sidebar
