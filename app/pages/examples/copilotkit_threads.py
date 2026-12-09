"""Stable chat thread ids for the CopilotKit example tabs.

The runtime keeps each thread on the server (``conversation_store``). A chat
that mounts again with the same ``thread_id`` (tab switch, page reload) gets
its history back, cards included. The id lives in the Reflex session.
"""

from uuid import uuid4

import reflex as rx


class CopilotKitThreadState(rx.State):
    session_key: str = ""

    @rx.event
    def ensure_session_key(self) -> None:
        if not self.session_key:
            self.session_key = uuid4().hex

    @rx.event
    def new_conversation(self) -> None:
        """Start fresh threads; the old ones stay stored."""
        self.session_key = uuid4().hex


def thread_id(agent_id: str) -> str:
    """The session's thread id for one agent (a Reflex var in an f-string)."""
    return f"{agent_id}-{CopilotKitThreadState.session_key}"


def has_thread() -> rx.Var:
    return CopilotKitThreadState.session_key != ""
