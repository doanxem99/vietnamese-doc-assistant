from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"


def test_ui_polish_content_is_present() -> None:
    page = (WEB / "app" / "page.tsx").read_text(encoding="utf-8")
    not_found = (WEB / "app" / "not-found.tsx").read_text(encoding="utf-8")
    history = (WEB / "components" / "ConversationHistory.tsx").read_text(encoding="utf-8")
    sidebar = (WEB / "components" / "WorkspaceSidebar.tsx").read_text(encoding="utf-8")
    chat = (WEB / "components" / "ChatPanel.tsx").read_text(encoding="utf-8")
    account = (WEB / "app" / "account" / "page.tsx").read_text(encoding="utf-8")
    globals_css = (WEB / "app" / "globals.css").read_text(encoding="utf-8")

    assert "Dữ liệu mẫu trong hệ thống là dữ liệu tổng hợp" not in page
    assert "Chính sách dữ liệu" in page
    assert "REFUSAL_PREFIX" in page
    assert "setSelectedCitationNumber(number)" in page
    assert "Không tìm thấy trang" in not_found
    assert "<svg" in not_found
    assert 'href="/"' in not_found
    assert "Intl.DateTimeFormat" in history
    assert "line-clamp-2" in history
    assert "created_at" in history
    assert "sortFiles" in sidebar
    assert "CLEANING_DISMISSED_STORAGE_KEY" in sidebar
    assert "localStorage" in sidebar
    assert "flex-nowrap" in sidebar
    assert 'className="min-h-8 min-w-0 flex-1 truncate' in sidebar
    assert "tabIndex={-1}" in sidebar
    assert "title={file.original_name}" in sidebar
    assert "max-w-[72ch]" in chat
    assert "onCitationSelect(citation, number)" in chat
    assert "onCitationSelect(citation, index + 1)" in chat
    assert "Đăng xuất" in account
    assert "--line-strong" in globals_css
    assert "border-line-strong" in (WEB / "components" / "AuthForm.tsx").read_text(encoding="utf-8")
