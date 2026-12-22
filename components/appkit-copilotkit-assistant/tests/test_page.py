"""The page parts compile, and the router needs a store."""

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from pydantic_ai.conversation_store import InMemoryConversationStore

from appkit_assistant.backend.schemas import Suggestion
from appkit_assistant.configuration import AssistantConfig  # noqa: F401
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit_assistant import setup
from appkit_copilotkit_assistant.components.thread_chat import _PARTS
from appkit_copilotkit_assistant.configuration import EmbeddingConfig, FilesConfig
from appkit_copilotkit_assistant.state import ChatState
from appkit_copilotkit_assistant.texts import (
    notice_text,
    run_error_text,
    upload_error_text,
)
from appkit_copilotkit_assistant.ui import assistant_chat, load_assistant, thread_list


def test_the_page_parts_render() -> None:
    chat = assistant_chat(
        welcome_message="Hi", suggestions=[Suggestion(prompt="Ask", icon="cloud")]
    )
    assert "/api/assistant/chat" in str(chat.render())
    assert "Neuer Chat" in str(thread_list().render())
    assert len(load_assistant()) == 3


def test_a_click_changes_the_chat_before_the_server_answers() -> None:
    clicked = "appkit_assistant_opening"
    assert clicked in str(thread_list().render())
    assert clicked in str(assistant_chat().render())


def test_the_threads_are_loaded_before_the_slower_choices() -> None:
    assert load_assistant()[0] is ChatState.load


def test_threads_need_a_store(monkeypatch: pytest.MonkeyPatch) -> None:
    config = CopilotKitConfig(conversation_store="none")
    monkeypatch.setattr(setup, "copilotkit_config", lambda: config)
    with pytest.raises(RuntimeError, match="conversation_store"):
        setup.create_assistant_router()


def test_the_router_registers_what_the_page_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    embedding = EmbeddingConfig(model="e", api_key=SecretStr("k"), dimensions=8)
    config = FilesConfig(embedding=embedding)
    monkeypatch.setattr(setup, "files_config", lambda: config)
    router = setup.create_assistant_router(store=InMemoryConversationStore())
    app = FastAPI()
    app.include_router(router)
    paths = app.openapi()["paths"]
    assert "/api/assistant/files/{file_id}" in paths
    assert "/api/assistant/chat/agent/{agent_id}/run" in paths
    assert setup.assistant_files().config is config
    assert setup.assistant_threads()


def test_codes_become_texts() -> None:
    assert upload_error_text("file_too_large", "a.pdf").startswith("a.pdf: Die Datei")
    assert upload_error_text("", "") == "Der Upload ist fehlgeschlagen."
    assert notice_text("files_text_cut")
    assert notice_text("whatever") == ""


def test_unknown_errors_get_a_general_text() -> None:
    assert run_error_text("whatever") == run_error_text("run_failed")


def test_every_part_of_the_chat_is_an_asset() -> None:
    folder = Path(setup.__file__).parent / "components"
    shipped = {
        "thread_chat.jsx",
        *(Path(str(part).partition("?")[0]).name for part in _PARTS),
    }
    imported = {
        name
        for file in folder.glob("*.jsx")
        for name in re.findall(r'from "\./(.+?)"', file.read_text())
    }
    assert imported <= shipped
