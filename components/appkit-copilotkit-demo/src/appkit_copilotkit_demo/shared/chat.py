"""The chat sidebar of a demo tab."""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit_demo.shared.threads import has_thread, thread_id


def chat_sidebar(agent_id: str, title: str) -> rx.Component:
    """The open sidebar with the session's thread of ``agent_id``."""
    return rx.cond(
        has_thread(),
        ck.sidebar(
            agent_id=agent_id,
            thread_id=thread_id(agent_id),
            is_modal_default_open=True,
            labels={"modalHeaderTitle": title},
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
