"""The chat component, its settings and the browser bridge."""

import json

import pytest
import reflex as rx
from pydantic import ValidationError
from reflex.event import EventSpec

from appkit_copilotkit_assistant.bridge import (
    insert_chat_text,
    remove_chat_turn,
    retry_last_turn,
    set_chat_input,
)
from appkit_copilotkit_assistant.components import thread_chat
from appkit_copilotkit_assistant.models import (
    AttachmentSpec,
    ChatCommand,
    MessageAction,
)


def _props(component: rx.Component) -> str:
    return " ".join(str(p) for p in component.render()["props"])


def _js(spec: EventSpec) -> str:
    code = next(v for k, v in spec.args if str(k) == "javascript_code")
    return json.loads(str(code))


class TestThreadChat:
    def test_specs_and_slots_reach_the_browser(self) -> None:
        chat = thread_chat(
            thread_id="t1",
            attachments=AttachmentSpec(upload_url="/files", accept=".pdf"),
            commands=[ChatCommand(id="p1", label="summary", editable=True)],
            message_actions=[MessageAction(id="dl", label="Laden", icon="download")],
            toolbar=rx.text("model picker"),
        )
        props = _props(chat)
        assert '["upload_url"] : "/files"' in props
        assert '["editable"] : true' in props
        assert '["icon"] : "download"' in props
        assert "model picker" in props

    def test_unknown_icons_are_refused(self) -> None:
        with pytest.raises(ValidationError):
            MessageAction(id="x", label="X", icon="nope")

    def test_mounts_mantine_provider(self) -> None:
        wraps = thread_chat(thread_id="t1")._get_all_app_wrap_components()  # noqa: SLF001
        assert (44, "MantineProvider") in wraps


def test_bridge_calls_the_shown_chat() -> None:
    base = "window.__appkitAssistant?."
    assert f'{base}setInput?.("a\\"b")' in _js(set_chat_input('a"b'))
    assert f'{base}insertText?.("x")' in _js(insert_chat_text("x"))
    removed = _js(remove_chat_turn("u1", whole_turn=True))
    assert f'{base}removeTurn?.("u1", true)' in removed
    assert f"{base}retryLast?.()" in _js(retry_last_turn())
