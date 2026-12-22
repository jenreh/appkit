"""Moving the threads of the assistant before 2.0."""

import datetime as dt
import logging
from typing import Any

import pytest
from _assistant_test_support import make_files
from pydantic_ai.messages import ModelRequest, ModelResponse
from pydantic_ai.ui._utils import get_ui_message_id
from sqlalchemy import select, text

from appkit_assistant.backend.database.models import AssistantThread, Skill
from appkit_assistant.backend.schemas import Message, MessageType
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore
from appkit_copilotkit_assistant.chat.old_threads import (
    MigrationReport,
    ThreadMigration,
)
from appkit_copilotkit_assistant.chat.threads import AssistantThreads

pytestmark = pytest.mark.usefixtures("database")

USED = dt.datetime(2026, 3, 1, 12, tzinfo=dt.UTC)


def said(kind: MessageType, words: str, **extra: Any) -> dict[str, Any]:
    return Message(id=f"id-{words}", type=kind, text=words, **extra).model_dump()


HELLO = [said(MessageType.HUMAN, "Hallo"), said(MessageType.ASSISTANT, "Guten Tag")]


async def add_old_thread(thread_id: str = "t1", **values: Any) -> None:
    fields = {"user_id": 7, "ai_model": "gpt", "messages": HELLO, **values}
    async with get_asyncdb_session() as session:
        session.add(AssistantThread(thread_id=thread_id, updated_at=USED, **fields))


async def with_old_text() -> set[str]:
    """The threads whose text the old table still has."""
    async with get_asyncdb_session() as session:
        rows = (await session.scalars(select(AssistantThread))).all()
        return {row.thread_id for row in rows if row.messages or row.title}


async def migrate(*, dry_run: bool = False) -> MigrationReport:
    return await ThreadMigration(SqlConversationStore()).run(dry_run=dry_run)


@pytest.fixture
def threads() -> AssistantThreads:
    return AssistantThreads(SqlConversationStore(), make_files())


async def test_text_title_time_and_selection_move(threads: AssistantThreads) -> None:
    async with get_asyncdb_session() as session:
        skill = Skill(openai_id="skill_a", name="A", api_key_hash="h")
        session.add(skill)
        await session.flush()
        skill_id = skill.id
    await add_old_thread(
        title="Begrüßung", mcp_server_ids=[3], skill_openai_ids=["skill_a", "gone"]
    )

    assert await migrate() == MigrationReport(moved=1)

    [summary] = await threads.list(7)
    assert (summary.thread_id, summary.title) == ("t1", "Begrüßung")
    assert summary.updated_at == USED
    assert summary.selection is not None
    assert summary.selection.model_id == "gpt"
    assert summary.selection.mcp_server_ids == (3,)
    assert summary.selection.skill_ids == (skill_id,)
    conversation = await threads.load(7, "t1")
    assert conversation is not None
    question, answer = conversation.messages
    assert isinstance(question, ModelRequest)
    assert question.parts[0].content == "Hallo"
    assert get_ui_message_id(question) == "id-Hallo"
    assert isinstance(answer, ModelResponse)
    assert answer.text == "Guten Tag"


async def test_a_moved_thread_belongs_to_its_user_only(
    threads: AssistantThreads,
) -> None:
    await add_old_thread()
    await migrate()
    assert await threads.list(8) == []
    assert await threads.load(8, "t1") is None


async def test_attachments_become_names_and_status_messages_are_left_out(
    threads: AssistantThreads,
) -> None:
    await add_old_thread(
        messages=[
            said(MessageType.HUMAN, "Lies das", attachments=["a.pdf", "b.png"]),
            said(MessageType.ERROR, "Kaputt"),
            said(MessageType.ASSISTANT, ""),
            said(MessageType.ASSISTANT, "Gelesen"),
        ]
    )
    await migrate()
    conversation = await threads.load(7, "t1")
    assert conversation is not None
    question, answer = conversation.messages
    assert question.parts[0].content == "Lies das\n\n📎 a.pdf\n📎 b.png"
    assert isinstance(answer, ModelResponse)
    assert answer.text == "Gelesen"


async def test_an_untitled_thread_is_named_after_its_question(
    threads: AssistantThreads,
) -> None:
    await add_old_thread()
    await migrate()
    assert [t.title for t in await threads.list(7)] == ["Hallo"]


async def test_a_thread_without_a_model_is_still_listed(
    threads: AssistantThreads,
) -> None:
    await add_old_thread(ai_model="")
    await migrate()
    [summary] = await threads.list(7)
    assert summary.selection is None


async def test_running_twice_changes_nothing(threads: AssistantThreads) -> None:
    await add_old_thread()
    await migrate()
    before = await threads.list(7)
    assert await migrate() == MigrationReport(present=1)
    assert await threads.list(7) == before


async def test_a_dry_run_only_counts(threads: AssistantThreads) -> None:
    await add_old_thread()
    await add_old_thread("empty", messages=[])
    assert await migrate(dry_run=True) == MigrationReport(moved=1, empty=1)
    assert await threads.list(7) == []


async def test_an_unreadable_thread_does_not_stop_the_others(
    threads: AssistantThreads, caplog: pytest.LogCaptureFixture
) -> None:
    await add_old_thread("broken")
    await add_old_thread("fine")
    async with get_asyncdb_session() as session:
        await session.execute(
            text(
                "UPDATE assistant_thread SET messages = 'secret' "
                "WHERE thread_id = 'broken'"
            )
        )
    with caplog.at_level(logging.DEBUG):
        assert await migrate() == MigrationReport(moved=1, failed=1)
    assert "broken" in caplog.text
    assert "Hallo" not in caplog.text
    assert [t.thread_id for t in await threads.list(7)] == ["fine"]


async def test_a_deleted_thread_does_not_come_back(threads: AssistantThreads) -> None:
    await add_old_thread()
    await add_old_thread("t2")
    await migrate()
    await threads.delete(7, "t1")
    assert await with_old_text() == {"t2"}
    await migrate()
    assert [t.thread_id for t in await threads.list(7)] == ["t2"]


async def test_the_uploads_of_a_deleted_thread_can_still_be_found(
    threads: AssistantThreads,
) -> None:
    """Deleting the old row would delete them with it, see ``old_uploads``."""
    await add_old_thread()
    await threads.delete(7, "t1")
    async with get_asyncdb_session() as session:
        rows = (await session.scalars(select(AssistantThread.thread_id))).all()
    assert rows == ["t1"]


async def test_nobody_deletes_the_old_copy_of_someone_else(
    threads: AssistantThreads,
) -> None:
    await add_old_thread()
    await migrate()
    await threads.delete(8, "t1")
    assert await with_old_text() == {"t1"}


async def test_removed_text_is_removed_from_the_old_copy_too(
    threads: AssistantThreads,
) -> None:
    await add_old_thread()
    await migrate()
    assert not await threads.remove_turn(7, "t1", "id-Hallo", keep_question=False)
    assert await with_old_text() == set()
