"""The assistant's parts of a page."""

from appkit_copilotkit_assistant.ui.chat import (
    assistant_chat,
    forget_assistant,
    load_assistant,
)
from appkit_copilotkit_assistant.ui.files_admin import files_admin_table
from appkit_copilotkit_assistant.ui.thread_list import thread_list

__all__ = [
    "assistant_chat",
    "files_admin_table",
    "forget_assistant",
    "load_assistant",
    "thread_list",
]
