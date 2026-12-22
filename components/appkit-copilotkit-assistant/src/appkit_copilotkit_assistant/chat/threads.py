"""The assistant's threads, on top of the shared conversation store."""

import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import (
    ConversationConflict,
    ConversationRecord,
    ConversationStore,
)
from pydantic_ai.messages import ModelMessage
from pydantic_ai.ui._utils import get_ui_message_id

from appkit_copilotkit.backend.runtime import history_scope
from appkit_copilotkit_assistant.chat.attachments import referenced_file_ids
from appkit_copilotkit_assistant.chat.old_threads import forget_old_copy
from appkit_copilotkit_assistant.chat.selection import RunSelection
from appkit_copilotkit_assistant.chat.titles import (
    METADATA_KEY,
    is_question,
    question_title,
    thread_title,
)
from appkit_copilotkit_assistant.files.service import FileService
from appkit_copilotkit_assistant.runtime import RunningThread, RunRejectedError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ThreadSummary:
    thread_id: str
    title: str
    updated_at: dt.datetime
    selection: RunSelection | None
    """What was selected for the last run, to continue with the same tools."""


def without_turn(
    messages: Sequence[ModelMessage], turn_id: str, *, keep_question: bool
) -> list[ModelMessage]:
    """``messages`` without the turn that the user message ``turn_id`` began."""
    kept: list[ModelMessage] = []
    dropping = False
    for message in messages:
        if is_question(message):
            dropping = get_ui_message_id(message) == turn_id
            if dropping and keep_question:
                kept.append(message)
                continue
        if not dropping:
            kept.append(message)
    return kept


def _summary(record: ConversationRecord) -> ThreadSummary:
    stored = (record.metadata or {}).get(METADATA_KEY)
    try:
        selection = RunSelection.model_validate(stored)
    except ValidationError:
        selection = None
    return ThreadSummary(
        record.conversation_id, record.title or "", record.updated_at, selection
    )


def starting_thread(run: RunningThread) -> ThreadSummary:
    """A new thread, which is stored only when its first answer is complete."""
    try:
        selection = RunSelection.from_props(run.properties)
    except RunRejectedError:
        selection = None
    title = question_title(run.question) if run.question else ""
    return ThreadSummary(run.thread_id, title, dt.datetime.now(dt.UTC), selection)


class AssistantThreads:
    """List and change the threads of one user at a time, with their files."""

    def __init__(self, store: ConversationStore, files: FileService) -> None:
        self._store = store
        self._files = files

    async def list(self, user_id: int) -> list[ThreadSummary]:
        """The user's threads, last used first."""
        scope = history_scope(user_id)
        records = await self._store.list_conversations(scope=scope)
        return [
            _summary(record)
            for record in records
            if METADATA_KEY in (record.metadata or {})
        ]

    async def record_run(
        self, user_id: int, thread_id: str, selection: RunSelection
    ) -> None:
        """Keep the selection, and give an untitled thread its title."""
        scope = history_scope(user_id)
        conversation = await self.load(user_id, thread_id)
        record = await self._store.read_record(thread_id)
        if conversation is None or record is None:
            return
        metadata: dict[str, Any] = {
            **(record.metadata or {}),
            METADATA_KEY: selection.model_dump(mode="json"),
        }
        title = record.title or thread_title(conversation.messages)
        await self._store.update(thread_id, title=title, metadata=metadata, scope=scope)

    async def delete(self, user_id: int, thread_id: str) -> None:
        await self._store.delete(thread_id, scope=history_scope(user_id))
        await self._files.delete_thread(user_id, thread_id)
        await forget_old_copy(user_id, thread_id)

    async def remove_turn(
        self, user_id: int, thread_id: str, turn_id: str, *, keep_question: bool
    ) -> bool:
        """Delete a turn, or only its answer, for good.

        Returns:
            Whether the thread still has messages.
        """
        conversation = await self.load(user_id, thread_id)
        if conversation is None:
            return False
        kept = without_turn(conversation.messages, turn_id, keep_question=keep_question)
        if len(kept) < len(conversation.messages):
            await self.rewrite(user_id, conversation, kept)
            await self._files.keep_only(user_id, thread_id, referenced_file_ids(kept))
            await forget_old_copy(user_id, thread_id)
        return bool(kept)

    async def load(self, user_id: int, thread_id: str) -> Conversation | None:
        return await self._store.load(thread_id, scope=history_scope(user_id))

    async def rewrite(
        self, user_id: int, conversation: Conversation, messages: Sequence[ModelMessage]
    ) -> None:
        """Replace the messages of a loaded thread.

        The store only appends and would keep replaced messages as a branch.
        Removed text must not survive there, so the thread is written anew.

        Raises:
            ConversationConflict: If the thread changed since it was loaded.
        """
        scope, thread_id = history_scope(user_id), conversation.conversation_id
        record = await self._store.read_record(thread_id)
        if record is None or record.revision != conversation.revision:
            raise ConversationConflict(thread_id)
        await self._store.delete(thread_id, scope=scope)
        if not messages:
            return
        rewritten = Conversation(messages=list(messages), conversation_id=thread_id)
        rewritten.usage = conversation.usage
        await self._store.save(rewritten, scope=scope)
        await self._store.update(
            thread_id, title=record.title, metadata=record.metadata, scope=scope
        )


__all__ = [
    "AssistantThreads",
    "ConversationConflict",
    "ThreadSummary",
    "starting_thread",
    "thread_title",
    "without_turn",
]
