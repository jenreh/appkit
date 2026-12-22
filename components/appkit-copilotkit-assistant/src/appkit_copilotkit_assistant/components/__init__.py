"""Reflex components of the assistant."""

from appkit_copilotkit_assistant.components.thread_chat import ThreadChat

thread_chat = ThreadChat.create

__all__ = ["ThreadChat", "thread_chat"]
