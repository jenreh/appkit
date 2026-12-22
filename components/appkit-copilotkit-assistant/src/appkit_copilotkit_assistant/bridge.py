"""Events that act on the chat shown in the browser."""

import reflex as rx
from reflex.event import EventSpec
from reflex.vars.base import LiteralVar


def _call(function: str, *args: str | bool) -> EventSpec:
    # Without a mounted chat there is nothing to do.
    values = ", ".join(str(LiteralVar.create(arg)) for arg in args)
    return rx.call_script(f"window.__appkitAssistant?.{function}?.({values})")


def set_chat_input(text: str) -> EventSpec:
    """Put ``text`` into the composer."""
    return _call("setInput", text)


def insert_chat_text(text: str) -> EventSpec:
    """Add ``text`` to the end of the composer."""
    return _call("insertText", text)


def remove_chat_turn(turn_id: str, *, whole_turn: bool) -> EventSpec:
    """Hide a turn's answer, or the whole turn."""
    return _call("removeTurn", turn_id, whole_turn)


def retry_last_turn() -> EventSpec:
    """Send the last user message again."""
    return _call("retryLast")
