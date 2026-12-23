from __future__ import annotations

from pathlib import Path

PRIVACY_PAGE = Path(__file__).resolve().parents[1] / "apps" / "web" / "app" / "privacy" / "page.tsx"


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
