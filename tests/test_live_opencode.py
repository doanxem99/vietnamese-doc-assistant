import os

import pytest

from core.llm import ChatMessage, OpenCodeGoClient, OpenCodeGoConfig

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_LIVE_LLM_TESTS") != "1",
    reason="live OpenCode Go smoke test is opt-in",
)


def test_live_chat_and_embedding_smoke() -> None:
    client = OpenCodeGoClient(OpenCodeGoConfig.from_env())

    chat_response = client.chat(
        [ChatMessage(role="user", content="Tra loi dung mot tu: ok")],
        temperature=0.0,
    )
    embedding_response = client.embed(["xin chao"])

    assert chat_response.content.strip()
    assert len(embedding_response.vectors) == 1
    assert embedding_response.vectors[0]
