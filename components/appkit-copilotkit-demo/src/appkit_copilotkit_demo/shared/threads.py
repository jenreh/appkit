"""Stable chat thread ids for the demo tabs.

The runtime keeps each thread on the server (``conversation_store``). A chat
that mounts again with the same ``thread_id`` (tab switch, page reload) gets
its history back, cards included. The id lives in the Reflex session.
"""

from collections.abc import Sequence
from typing import Any
from uuid import uuid4

import reflex as rx
from reflex.event import EventSpec

from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit_demo.shared.run_status import run_error_text


class DemoThreadState(rx.State):
    session_key: str = ""
    is_new: bool = False
    """Nobody has written in these threads yet, as far as this page knows."""

    @rx.event
    def ensure_session_key(self) -> None:
        self.is_new = not self.session_key
        if self.is_new:
            self.session_key = uuid4().hex

    @rx.event
    def new_conversation(self) -> None:
        """Start fresh threads; the old ones stay stored."""
        self.session_key = uuid4().hex
        self.is_new = True

    @rx.event
    def show_run_error(self, info: dict[str, Any]) -> EventSpec:
        """For tabs without a status card."""
        return rx.toast.error(run_error_text(info))


def thread_id(agent_id: str) -> str:
    """The session's thread id for one agent (a Reflex var in an f-string)."""
    return f"{agent_id}-{DemoThreadState.session_key}"


def has_thread() -> rx.Var:
    return DemoThreadState.session_key != ""


def preload_threads(agent_ids: Sequence[str]) -> rx.Component:
    """Loads the chats of all tabs, so that switching tabs need not wait."""
    return rx.cond(
        has_thread(),
        rx.fragment(
            *(
                ck.thread_preload(
                    agent_id=agent_id,
                    thread_ids=[thread_id(agent_id)],
                    is_new=DemoThreadState.is_new,
                )
                for agent_id in agent_ids
            )
        ),
    )
