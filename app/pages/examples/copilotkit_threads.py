"""Stable chat thread ids for the CopilotKit example tabs.

The runtime keeps each thread on the server (``conversation_store``). A chat
that mounts again with the same ``thread_id`` (tab switch, page reload) gets
its history back, cards included. The id lives in the Reflex session.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, Final
from uuid import uuid4

import reflex as rx
from reflex.event import EventSpec

import appkit_mantine as mn
from appkit_copilotkit import copilotkit as ck

_ERROR_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "model_rate_limited": (
            "The limit of requests to the model is reached. Try again in a minute."
        ),
        "model_overloaded": "The model is overloaded. Try again in a moment.",
    }
)


def run_error_text(info: Mapping[str, Any]) -> str:
    """What the page says about a failed run (payload of ``on_run_error``)."""
    return _ERROR_TEXTS.get(str(info.get("code")), str(info.get("message", "")))


class CopilotKitThreadState(rx.State):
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
    return f"{agent_id}-{CopilotKitThreadState.session_key}"


def has_thread() -> rx.Var:
    return CopilotKitThreadState.session_key != ""


def preload_threads(agent_ids: Sequence[str]) -> rx.Component:
    """Loads the chats of all tabs, so that switching tabs need not wait."""
    return rx.cond(
        has_thread(),
        rx.fragment(
            *(
                ck.thread_preload(
                    agent_id=agent_id,
                    thread_ids=[thread_id(agent_id)],
                    is_new=CopilotKitThreadState.is_new,
                )
                for agent_id in agent_ids
            )
        ),
    )


def _empty_sidebar() -> rx.Component:
    return mn.center(
        mn.loader(size="sm"),
        pos="fixed",
        top=0,
        right=0,
        h="100dvh",
        w="min(100%, 480px)",
        bg="var(--mantine-color-body)",
        style={
            "zIndex": 1200,
            "borderLeft": "1px solid var(--mantine-color-default-border)",
        },
    )


def sidebar_frame(provider: rx.Component) -> rx.Component:
    """Keeps the place of a chat sidebar until it is loaded."""
    return ck.loading_frame(provider, placeholder=_empty_sidebar())
