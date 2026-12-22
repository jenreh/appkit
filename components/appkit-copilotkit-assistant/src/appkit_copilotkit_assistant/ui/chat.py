"""The chat of the assistant page."""

from collections.abc import Sequence
from typing import Any

import reflex as rx
from reflex.event import EventType

import appkit_mantine as mn
from appkit_assistant.backend.schemas import Suggestion
from appkit_assistant.components.prompt_edit_modal import prompt_edit_modal
from appkit_assistant.state.user_prompt_state import UserPromptState
from appkit_copilotkit.components.copilotkit import (
    CopilotKitProvider,
    ThreadPreload,
    default_runtime_url,
)
from appkit_copilotkit.components.loading import loading_frame
from appkit_copilotkit_assistant.bridge import OPENING, set_chat_input
from appkit_copilotkit_assistant.chat.agent import AGENT_ID
from appkit_copilotkit_assistant.components import thread_chat
from appkit_copilotkit_assistant.configuration import files_config
from appkit_copilotkit_assistant.files.api import FILES_PREFIX
from appkit_copilotkit_assistant.files.kinds import ACCEPT
from appkit_copilotkit_assistant.models import MessageAction
from appkit_copilotkit_assistant.setup import CHAT_PREFIX
from appkit_copilotkit_assistant.state.chat import DELETE, DOWNLOAD, ChatState
from appkit_copilotkit_assistant.state.prompts import PromptPaletteState
from appkit_copilotkit_assistant.state.selection import ChatSelectionState
from appkit_copilotkit_assistant.texts import (
    CHAT_LABELS,
    COMMAND_LABELS,
    EDIT_LABELS,
    TOOL_LABELS,
)
from appkit_copilotkit_assistant.ui.sign_in import sign_in_card, sign_in_listener
from appkit_copilotkit_assistant.ui.toolbar import chat_toolbar

MESSAGE_ACTIONS = [
    MessageAction(
        id=DOWNLOAD, label="Herunterladen", icon="download", roles=["assistant"]
    ),
    MessageAction(
        id=DELETE,
        label="Löschen",
        icon="trash",
        confirm="Möchtest du diese Nachricht wirklich löschen?",
    ),
]


def load_assistant() -> list[EventType[()]]:
    """The ``on_load`` events of a page that shows the assistant."""
    return [ChatState.load, ChatSelectionState.load, PromptPaletteState.load]


def forget_assistant() -> list[EventType[()]]:
    """The events of a logout: nothing of this user stays in the browser session."""
    return [ChatState.forget, ChatSelectionState.forget, PromptPaletteState.forget]


def shown_thread() -> rx.Var[str]:
    """The thread the user clicked last, or else the one the server has open."""
    return rx.cond(OPENING.value != "", OPENING.value, ChatState.thread_id)


def _shown_is_new() -> rx.Var[bool]:
    clicked = OPENING.value
    return rx.cond(
        (clicked == "") | (clicked == ChatState.thread_id),
        ChatState.is_new,
        clicked == ChatState.next_thread_id,
    )


def _attachments() -> dict[str, Any]:
    return {
        "upload_url": default_runtime_url(FILES_PREFIX),
        "accept": ACCEPT,
        "max_size": files_config().max_file_bytes,
        "enabled": ChatSelectionState.can_attach,
    }


def _welcome(message: str, suggestions: Sequence[Suggestion]) -> rx.Component:
    return mn.stack(
        mn.title(message, order=2, fw=500),
        mn.group(
            *(
                mn.button(
                    suggestion.prompt,
                    left_section=rx.icon(suggestion.icon, size=16)
                    if suggestion.icon
                    else None,
                    on_click=set_chat_input(suggestion.prompt),
                    variant="light",
                    radius="md",
                    h="auto",
                    mih="36px",
                    py="6px",
                    custom_attrs={
                        "styles": {
                            "label": {"whiteSpace": "normal", "textAlign": "left"}
                        }
                    },
                )
                for suggestion in suggestions
            ),
            gap="sm",
        ),
        gap="lg",
    )


def assistant_chat(
    *,
    welcome_message: str = "",
    suggestions: Sequence[Suggestion] = (),
    **props: Any,
) -> rx.Component:
    """Messages and composer of the open thread. Needs a height."""
    return loading_frame(
        rx.cond(
            ChatState.thread_id != "",
            CopilotKitProvider.create(
                thread_chat(
                    agent_id=AGENT_ID,
                    thread_id=shown_thread(),
                    is_new=_shown_is_new(),
                    can_send=ChatSelectionState.can_send,
                    labels=dict(CHAT_LABELS),
                    edit_labels=dict(EDIT_LABELS),
                    commands=PromptPaletteState.commands,
                    command_labels=dict(COMMAND_LABELS),
                    commands_loading=PromptPaletteState.loading,
                    message_actions=MESSAGE_ACTIONS,
                    allow_edit=True,
                    allow_regenerate=True,
                    tool_labels=dict(TOOL_LABELS),
                    toolbar=chat_toolbar(),
                    welcome=_welcome(welcome_message, suggestions),
                    banner=sign_in_card(),
                    on_command=PromptPaletteState.use,
                    on_command_edit=UserPromptState.open_edit_modal,
                    on_command_create=UserPromptState.open_new_modal,
                    on_commands_open=PromptPaletteState.load,
                    on_message_action=ChatState.act_on_message,
                    on_run_start=ChatState.watch_runs,
                    on_run_end=ChatState.finish_run,
                    attachments=_attachments(),
                    on_notice=ChatState.show_notice,
                    on_upload_failed=ChatState.report_failed_upload,
                ),
                runtime_url=default_runtime_url(CHAT_PREFIX),
                agent_id=AGENT_ID,
                a2ui=True,
                properties=ChatSelectionState.run_properties,
            ),
        ),
        ThreadPreload.create(
            runtime_url=default_runtime_url(CHAT_PREFIX),
            agent_id=AGENT_ID,
            thread_ids=ChatState.recent_thread_ids,
        ),
        sign_in_listener(),
        prompt_edit_modal(),
        **{"h": "100%", "mih": 0, **props},
    )
