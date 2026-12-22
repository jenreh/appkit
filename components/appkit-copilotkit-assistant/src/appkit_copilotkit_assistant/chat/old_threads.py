"""The threads of the assistant before 2.0: moving them, and forgetting them.

The old table stays for one release as a backup. A thread a user deletes must
not survive there, nor come back when the migration runs again.
"""

import datetime as dt
import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from pydantic import ValidationError
from pydantic_ai.conversation_store import (
    ConversationConflict,
    ConversationEntry,
    ConversationRecord,
    ConversationStore,
)
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.ui._utils import set_ui_message_id
from sqlalchemy import select, update

from appkit_assistant.backend.database.models import AssistantThread, Skill
from appkit_assistant.backend.schemas import Message, MessageType
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.runtime import history_scope
from appkit_copilotkit_assistant.chat.selection import RunSelection
from appkit_copilotkit_assistant.chat.titles import METADATA_KEY, thread_title

logger = logging.getLogger(__name__)

ATTACHMENT_MARK: Final = "📎"


class _Outcome(StrEnum):
    MOVED = "moved"
    PRESENT = "present"
    EMPTY = "empty"
    FAILED = "failed"


@dataclass(frozen=True)
class MigrationReport:
    moved: int = 0
    present: int = 0
    """Moved by an earlier run."""
    empty: int = 0
    failed: int = 0


class ThreadMigration:
    """Copy old threads into the conversation store.

    Each thread is written in one transaction, so a run that was interrupted
    is continued by starting it again.
    """

    def __init__(self, store: ConversationStore) -> None:
        self._store = store

    async def run(self, *, dry_run: bool = False) -> MigrationReport:
        async with get_asyncdb_session() as session:
            # Not whole rows: reading one fails if it can't be decrypted.
            query = select(AssistantThread.id, AssistantThread.thread_id)
            rows = (await session.execute(query.order_by(AssistantThread.id))).all()
            skills = await session.execute(select(Skill.openai_id, Skill.id))
            skill_ids: dict[str, int] = dict(skills.tuples().all())
        outcomes = Counter(
            [
                await self._move(row_id, thread_id, skill_ids, dry_run=dry_run)
                for row_id, thread_id in rows
            ]
        )
        return MigrationReport(**{str(o): n for o, n in outcomes.items()})

    async def _move(
        self,
        row_id: int,
        thread_id: str,
        skill_ids: Mapping[str, int],
        *,
        dry_run: bool,
    ) -> _Outcome:
        if await self._store.read_record(thread_id):
            return _Outcome.PRESENT
        try:
            async with get_asyncdb_session() as session:
                thread = await session.get_one(AssistantThread, row_id)
                record, entries = _converted(thread, skill_ids)
            if not entries:
                return _Outcome.EMPTY
            if not dry_run:
                await self._store.write_record(
                    record, new_entries=entries, expected_revision=None
                )
        except ConversationConflict:
            return _Outcome.PRESENT
        except Exception as exc:
            # The error's text could quote the thread.
            logger.error("Thread %s not moved: %s", thread_id, type(exc).__name__)
            return _Outcome.FAILED
        logger.debug("Thread %s: %d messages", thread_id, len(entries))
        return _Outcome.MOVED


async def forget_old_copy(user_id: int, thread_id: str) -> None:
    """Remove the text that the old table still has of a thread.

    The row stays: deleting it would delete the list of its files at OpenAI,
    which ``delete-openai-files`` needs. Without text it isn't moved again.
    """
    async with get_asyncdb_session() as session:
        await session.execute(
            update(AssistantThread)
            .where(
                AssistantThread.thread_id == thread_id,
                AssistantThread.user_id == user_id,
            )
            .values(title="", messages=[])
        )


def _converted(
    thread: AssistantThread, skill_ids: Mapping[str, int]
) -> tuple[ConversationRecord, list[ConversationEntry]]:
    old = [Message.model_validate(message) for message in thread.messages or []]
    messages = _messages(old, _aware(thread.created_at))
    selection = _selection(thread, skill_ids)
    entries = _chained(messages)
    record = ConversationRecord(
        conversation_id=thread.thread_id,
        head_id=entries[-1].id if entries else None,
        scope=history_scope(thread.user_id),
        title=thread.title or thread_title(messages),
        metadata={METADATA_KEY: selection and selection.model_dump(mode="json")},
        updated_at=_aware(thread.updated_at),
    )
    return record, entries


def _messages(old: Iterable[Message], when: dt.datetime) -> list[ModelMessage]:
    """What was asked and answered. Errors and status messages stay behind."""
    messages: list[ModelMessage] = []
    for message in old:
        text = "\n\n".join(filter(None, [message.text, _file_names(message)]))
        if not text.strip():
            continue
        converted: ModelMessage
        match message.type:
            case MessageType.HUMAN:
                question = UserPromptPart(content=text, timestamp=when)
                converted = ModelRequest(parts=[question])
            case MessageType.ASSISTANT:
                converted = ModelResponse(parts=[TextPart(text)], timestamp=when)
            case _:
                continue
        # The chat edits and deletes turns by these ids.
        set_ui_message_id(converted, message.id)
        messages.append(converted)
    return messages


def _file_names(message: Message) -> str:
    return "\n".join(f"{ATTACHMENT_MARK} {name}" for name in message.attachments)


def _selection(
    thread: AssistantThread, skill_ids: Mapping[str, int]
) -> RunSelection | None:
    known = [skill_ids[i] for i in thread.skill_openai_ids or [] if i in skill_ids]
    try:
        return RunSelection(
            model_id=thread.ai_model,
            mcp_server_ids=tuple(thread.mcp_server_ids or ()),
            skill_ids=tuple(known),
        )
    except ValidationError:
        return None


def _chained(messages: Sequence[ModelMessage]) -> list[ConversationEntry]:
    entries: list[ConversationEntry] = []
    for message in messages:
        parent_id = entries[-1].id if entries else None
        entries.append(ConversationEntry(parent_id=parent_id, message=message))
    return entries


def _aware(value: dt.datetime) -> dt.datetime:
    """SQLite drops the time zone; stored times are UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)
