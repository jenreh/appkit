"""Chat for one server-held thread, built from CopilotKit's chat slots."""

from typing import Any

import reflex as rx
from pydantic import BaseModel
from reflex.event import EventHandler
from reflex.vars.base import Var
from reflex_components_lucide.icon import LUCIDE_LIBRARY

from appkit_copilotkit.components.copilotkit import CopilotKitBase
from appkit_copilotkit_assistant.models import ChatCommand
from appkit_mantine.base import MANTINE_VERSION, MantineComponentBase

# importable_path omits the ?v= content hash, which Vite would cache immutably.
_LIBRARY = rx.asset("thread_chat.jsx", shared=True).importable_path
# Declared here so they land next to the chat, which imports them relatively.
_PARTS = [
    rx.asset(name, shared=True)
    for name in (
        "chat_context.jsx",
        "command_palette.jsx",
        "composer.jsx",
        "markdown.jsx",
        "tool_calls.jsx",
    )
]


def _dump_models(value: Any) -> Any:
    """Plain data of (a list of) Pydantic specs; vars and dicts stay as is."""
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump_models(item) for item in value]
    return value


class ThreadChat(CopilotKitBase):
    """Chat for one server-held thread, with room for the app's own controls.

    ``toolbar`` sits below the composer, ``banner`` above it
    and ``welcome`` shows while the thread is empty; all three take Reflex
    components. Editing or regenerating replaces the turn and everything after
    it; the ``conversation_store`` keeps the old branch.

    ``on_message_action`` receives the action id and ``{"id", "turn_id",
    "role", "text"}``. ``turn_id`` is the id of the turn's user message, which
    is also known to the server.
    """

    library = _LIBRARY
    tag = "ThreadChat"
    lib_dependencies: list[str] = [
        *CopilotKitBase.lib_dependencies,
        f"@mantine/core@{MANTINE_VERSION}",
        f"@mantine/hooks@{MANTINE_VERSION}",
        LUCIDE_LIBRARY,
        # CopilotKit's Markdown renderer; the range keeps it to one copy.
        "streamdown@^1.3.0",
    ]

    agent_id: Var[str]
    thread_id: Var[str]
    is_new: Var[bool]
    """The thread is not stored yet, so it shows ``welcome`` without waiting."""
    can_send: Var[bool]
    """Whether a message may be sent already; the user can always type."""
    labels: Var[dict[str, str]]
    edit_labels: Var[dict[str, str]]
    """Texts of the edit form: ``cancel`` and ``submit``."""
    attachments: Var[dict[str, Any]]
    commands: Var[list[ChatCommand]]
    """Entries of the menu that a ``/`` in the composer opens."""
    command_labels: Var[dict[str, str]]
    """Texts of that menu: ``create``, ``edit`` and ``empty``."""
    commands_loading: Var[bool]
    message_actions: Var[list[dict[str, Any]]]
    allow_edit: Var[bool]
    allow_regenerate: Var[bool]
    tool_labels: Var[dict[str, str]]
    """Texts of a tool call: ``tool``, ``input`` and ``result``."""
    toolbar: Var[Any]
    banner: Var[Any]
    welcome: Var[Any]

    on_command: EventHandler[lambda command_id: [command_id]]
    """A command was picked; its ``/...`` is already gone from the composer."""
    on_command_edit: EventHandler[lambda command_id: [command_id]]
    on_command_create: EventHandler[rx.event.no_args_event_spec]
    on_commands_open: EventHandler[rx.event.no_args_event_spec]
    on_message_action: EventHandler[lambda action_id, message: [action_id, message]]
    on_notice: EventHandler[lambda code: [code]]
    """The run has a hint for the user (a code)."""
    on_upload_failed: EventHandler[lambda failure: [failure]]
    """Receives ``{"reason", "name", "message"}``."""
    on_run_start: EventHandler[rx.event.no_args_event_spec]
    """A run begins, or the chat connects to a thread."""
    on_run_end: EventHandler[lambda run: [run]]
    """Receives ``{"thread_id", "code", "message"}``; ``code`` is empty unless
    the run failed or was refused."""

    @classmethod
    def create(cls, **props: Any) -> rx.Component:
        for name in ("attachments", "message_actions"):
            if name in props:
                props[name] = _dump_models(props[name])
        return super().create(**props)

    @staticmethod
    def _get_app_wrap_components() -> dict[tuple[int, str], rx.Component]:
        return MantineComponentBase._get_app_wrap_components()  # noqa: SLF001
